"""PDF con tablas paginadas y gráficos vectoriales generados en el servidor."""
from datetime import date, datetime, time
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from threading import Lock
from xml.sax.saxutils import escape

import reportlab
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors, pagesizes
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .report_data import text

TEAL=colors.HexColor("#238a99")
INK=colors.HexColor("#203d49")
MUTED=colors.HexColor("#587582")
LIGHT=colors.HexColor("#f0f6f8")
PAGE=pagesizes.landscape(pagesizes.A4)
WIDTH=PAGE[0]-64
FONT_LOCK=Lock()


def _fonts():
    with FONT_LOCK:
        if "GoClinicalSans" not in pdfmetrics.getRegisteredFontNames():
            folder=Path(reportlab.__file__).parent/"fonts"
            pdfmetrics.registerFont(TTFont("GoClinicalSans",str(folder/"Vera.ttf")))
            pdfmetrics.registerFont(TTFont("GoClinicalSans-Bold",str(folder/"VeraBd.ttf")))
            pdfmetrics.registerFontFamily("GoClinicalSans",normal="GoClinicalSans",bold="GoClinicalSans-Bold")


def _money(value,decimals=0):
    formatted=f"{Decimal(value):,.{decimals}f}".replace(",","~").replace(".",",").replace("~",".")
    return "$"+formatted


def _format(value,kind):
    if value is None: return "-"
    if kind=="money": return _money(value)
    if kind=="money_decimal": return _money(value,2)
    if kind=="percent": return f"{float(value)*100:.1f}".replace(".",",")+" %"
    if isinstance(value,datetime): return value.strftime("%d-%m-%Y %H:%M")
    if isinstance(value,date): return value.strftime("%d-%m-%Y")
    if isinstance(value,time): return value.strftime("%H:%M")
    if kind=="decimal": return f"{float(value):.1f}".replace(".",",")
    return str(value)


def _styles():
    base={"fontName":"GoClinicalSans","textColor":INK,"leading":11}
    return {
        "title":ParagraphStyle("gc-title",**{**base,"fontName":"GoClinicalSans-Bold","fontSize":21,"leading":27,"spaceAfter":10}),
        "heading":ParagraphStyle("gc-heading",**{**base,"fontName":"GoClinicalSans-Bold","fontSize":12,"leading":16,"spaceBefore":14,"spaceAfter":7,"keepWithNext":True}),
        "body":ParagraphStyle("gc-body",**{**base,"fontSize":9,"leading":13,"spaceAfter":7}),
        "note":ParagraphStyle("gc-note",**{**base,"textColor":MUTED,"fontSize":8,"leading":11,"spaceAfter":7}),
        "table-note":ParagraphStyle("gc-table-note",**{**base,"textColor":MUTED,"fontSize":8,"leading":11,"spaceAfter":7,"keepWithNext":True}),
        "cell":ParagraphStyle("gc-cell",**{**base,"fontSize":7.5,"leading":10}),
        "headcell":ParagraphStyle("gc-headcell",**{**base,"fontName":"GoClinicalSans-Bold","textColor":colors.white,"fontSize":7.5,"leading":10}),
        "kpi":ParagraphStyle("gc-kpi",**{**base,"fontName":"GoClinicalSans-Bold","fontSize":17,"leading":23}),
    }


def _p(value,style):
    return Paragraph(escape(text(value)).replace("\n","<br/>"),style)


def _section(story,title,columns,rows,styles,note="",widths=None):
    story.append(_p(title,styles["heading"]))
    if note: story.append(_p(note,styles["table-note"]))
    if not rows:
        story.append(_p("Sin registros para los filtros aplicados.",styles["body"]))
        return
    weights=widths or [column[2] for column in columns]
    col_widths=[WIDTH*weight/sum(weights) for weight in weights]
    cells=[[_p(column[1],styles["headcell"]) for column in columns]]
    for row in rows:
        cells.append([_p(_format(row.get(key),kind),styles["cell"]) for key,_,_,kind in columns])
    grid=LongTable(cells,colWidths=col_widths,repeatRows=1,splitByRow=1,splitInRow=1,hAlign="LEFT")
    grid.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),TEAL),("VALIGN",(0,0),(-1,-1),"TOP"),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,LIGHT]),
        ("LINEBELOW",(0,0),(-1,0),0.5,TEAL),("LINEBELOW",(0,1),(-1,-1),0.25,colors.HexColor("#dde7eb")),
        ("LEFTPADDING",(0,0),(-1,-1),6),("RIGHTPADDING",(0,0),(-1,-1),6),
        ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5),
    ]))
    story.append(grid)


def _states(data,width,height):
    drawing=Drawing(width,height)
    drawing.add(String(0,height-13,"Atenciones por estado",fontName="GoClinicalSans-Bold",fontSize=10,fillColor=INK))
    maximum=max(1,*[row["total"] for row in data["statuses"]])
    for i,row in enumerate(data["statuses"]):
        y=height-40-i*23
        drawing.add(String(0,y+2,row["name"],fontName="GoClinicalSans",fontSize=8,fillColor=INK))
        drawing.add(Rect(90,y,width-122,9,fillColor=LIGHT,strokeColor=None))
        drawing.add(Rect(90,y,(width-122)*row["total"]/maximum,9,fillColor=TEAL,strokeColor=None))
        drawing.add(String(width-7,y+1,str(row["total"]),textAnchor="end",fontName="GoClinicalSans-Bold",fontSize=8,fillColor=INK))
    return drawing


def _monthly(data,width,height):
    drawing=Drawing(width,height)
    drawing.add(String(0,height-13,"Pagos por mes de atención (CLP)",fontName="GoClinicalSans-Bold",fontSize=10,fillColor=INK))
    values=data["trend"][-12:]
    if not values:
        drawing.add(String(0,70,"Sin registros para graficar.",fontName="GoClinicalSans",fontSize=9,fillColor=MUTED))
        return drawing
    maximum=max(1,*[row["collected"] for row in values])
    step=(width-8)/len(values)
    for i,row in enumerate(values):
        bar_height=(height-65)*row["collected"]/maximum
        x=i*step+step*0.2
        drawing.add(Rect(x,25,step*0.6,bar_height,fillColor=TEAL,strokeColor=None))
        label=row["month"][5:]+"/"+row["month"][2:4]
        drawing.add(String(x+step*0.3,12,label,textAnchor="middle",fontName="GoClinicalSans",fontSize=7,fillColor=MUTED))
    drawing.add(Line(0,25,width-8,25,strokeColor=colors.HexColor("#dce7eb"),strokeWidth=0.5))
    drawing.add(String(0,height-28,"Máximo: "+_money(max(row["collected"] for row in values)),fontName="GoClinicalSans",fontSize=7,fillColor=MUTED))
    return drawing


def create_pdf(data):
    _fonts()
    styles=_styles()
    output=BytesIO()
    doc=SimpleDocTemplate(output,pagesize=PAGE,leftMargin=32,rightMargin=32,topMargin=38,bottomMargin=32,
                          title="GoClinical - "+data["title"],author="GoClinical",pageCompression=1)
    story=[_p("GoClinical | "+data["title"],styles["title"]),
           _p(f'Cuenta: {data["user"]} | Perfil: {data["role"]} | Generado: {data["generated_at"]:%d-%m-%Y %H:%M} (America/Santiago)',styles["note"]),
           _p("Filtros aplicados: "+"; ".join(data["filter_labels"]),styles["body"])]
    summary=data["analytics"]["summary"]
    cards=[]
    for label,value in [("Atenciones",str(summary["total"])),("Pagos confirmados",_money(summary["collected"])),
                        ("Por cobrar",_money(summary["outstanding"])),("Finalizadas",str(summary["finished"]))]:
        cards.append([_p(label,styles["note"]),_p(value,styles["kpi"])])
    kpis=Table([cards],colWidths=[WIDTH/4]*4)
    kpis.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),LIGHT),("VALIGN",(0,0),(-1,-1),"TOP"),
                              ("TOPPADDING",(0,0),(-1,-1),10),("BOTTOMPADDING",(0,0),(-1,-1),10)]))
    story += [Spacer(1,7),kpis,Spacer(1,15)]
    chart_width=WIDTH/2-14
    charts=Table([[_states(data["analytics"],chart_width,160),_monthly(data["analytics"],chart_width,160)]],colWidths=[WIDTH/2]*2)
    charts.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),0)]))
    story += [charts,Spacer(1,9)]
    if len(data["analytics"]["trend"])>12:
        story.append(_p("El gráfico muestra los 12 meses con registros más recientes. La tabla mensual incluye todo el período.",styles["note"]))
    for note in data["notes"]: story.append(_p(note,styles["note"]))
    story.append(PageBreak())
    metric_rows=[]
    for metric in data["metrics"]:
        kind={"%":"percent","CLP":"money","CLP calculado":"money_decimal","de 5":"decimal"}.get(metric["unit"],"text")
        metric_rows.append({"label":metric["label"],"value":_format(metric["value"],kind) if metric["value"] is not None else "Sin evaluaciones","unit":metric["unit"]})
    _section(story,"Indicadores detallados",[("label","Indicador",55,"text"),("value","Valor",25,"text"),("unit","Unidad",20,"text")],metric_rows,styles)
    sections={section["key"]:section for section in data["tables"]}
    for key in ["Por estado","Mensual","Profesionales","Servicios"]:
        section=sections[key]
        _section(story,section["title"],section["columns"],section["rows"],styles,section["note"])
    story.append(PageBreak())
    visits=sections["Atenciones"]["rows"]
    compact=[]
    for row in visits:
        compact.append({**row,"schedule":_format(row["date"],"date")+"\n"+_format(row["time"],"time"),
                        "service_category":row["service"]+"\nCategoría: "+row["category"],
                        "people":"Paciente: "+row["patient"]+"\nProfesional: "+row["professional"]})
    _section(story,"Detalle de todas las atenciones",[("code","Folio",7,"text"),("schedule","Fecha / hora",10,"text"),
             ("service_category","Servicio / categoría",18,"text"),("people","Participantes",20,"text"),("status","Atención",11,"text"),
             ("payment","Pago",10,"text"),("price","Precio CLP",10,"money"),("duration","Minutos",6,"integer")],compact,styles,sections["Atenciones"]["note"])
    _section(story,"Datos complementarios de las atenciones",[("code","Folio",8,"text"),("address","Dirección",25,"text"),
             ("flow_order","Orden Flow",16,"text"),("created_at","Reserva creada",18,"datetime"),("notice","Aviso operativo",33,"text")],visits,styles)
    if "Transacciones" in sections:
        story.append(PageBreak())
        section=sections["Transacciones"]
        compact=[{**row,"people":row["patient"]+"\n"+row["professional"]} for row in section["rows"]]
        columns=[("id","Intento",6,"integer"),("code","Folio",8,"text"),("created_at","Fecha del intento",13,"datetime"),
                 ("flow_order","Orden Flow",13,"text"),("service","Servicio",19,"text"),("people","Paciente / profesional",19,"text"),
                 ("amount","Monto CLP",11,"money"),("status","Estado",11,"text")]
        _section(story,section["title"],columns,compact,styles,section["note"])
    for key in ["Evaluaciones","Honorarios","Operación","Boletas de ejemplo"]:
        if key in sections:
            section=sections[key]
            _section(story,section["title"],section["columns"],section["rows"],styles,section["note"])

    def decorate(canvas,current_doc):
        canvas.saveState()
        canvas.setFont("GoClinicalSans",7)
        canvas.setFillColor(MUTED)
        canvas.drawString(32,PAGE[1]-20,"GoClinical - "+data["title"])
        canvas.drawString(32,16,"Registros descargados por "+text(data["user"])[:90])
        canvas.drawRightString(PAGE[0]-32,16,f"Página {current_doc.page}")
        canvas.restoreState()
    doc.build(story,onFirstPage=decorate,onLaterPages=decorate)
    output.seek(0)
    return output
