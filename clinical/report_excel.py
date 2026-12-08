"""Generador de exportaciones XLSX para la instalación Django del cliente."""
from datetime import datetime
from io import BytesIO
from math import ceil

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from .report_data import text

INK="203D49"
TEAL="238A99"
LINE="DCE7EB"
FORMATS={"integer":"#,##0", "money":'"$"#,##0', "money_decimal":'"$"#,##0.00',
         "decimal":"0.0", "percent":"0.0%", "date":"dd-mm-yyyy", "datetime":"dd-mm-yyyy hh:mm", "time":"hh:mm"}
HEADER=7


def _put(cell,value,kind="text"):
    if isinstance(value,str):
        cell.value=text(value)
        # Conservar el texto literal: nombres o comentarios nunca son fórmulas.
        cell.data_type="s"
    elif isinstance(value,datetime):
        cell.value=timezone.localtime(value).replace(tzinfo=None) if timezone.is_aware(value) else value
    else:
        cell.value=value
    cell.font=Font(name="Calibri",size=10,color=INK)
    cell.alignment=Alignment(vertical="top",wrap_text=True)
    if kind in FORMATS: cell.number_format=FORMATS[kind]


def _base(wb,name,title,columns,data,note):
    ws=wb.create_sheet(name)
    ws.sheet_view.showGridLines=False
    ws.sheet_view.zoomScale=90
    ws.sheet_properties.pageSetUpPr.fitToPage=True
    ws.sheet_properties.outlinePr.summaryRight=False
    ws.sheet_properties.tabColor=TEAL
    ws.column_dimensions["A"].width=2
    for index,(_,_,width,_) in enumerate(columns,2): ws.column_dimensions[get_column_letter(index)].width=width
    last=max(4,len(columns)+1)
    end=get_column_letter(last)
    for row in [2,4,5]: ws.merge_cells(f"B{row}:{end}{row}")
    _put(ws["B2"],"GoClinical | "+title)
    ws["B2"].font=Font(name="Calibri",size=14,bold=True,color=TEAL)
    ws.row_dimensions[2].height=26
    for col in range(2,last+1): ws.cell(2,col).border=Border(bottom=Side(style="thin",color=TEAL))
    _put(ws["B3"],name)
    ws["B3"].font=Font(name="Calibri",size=10,bold=True,color=INK)
    metadata=f'Generado: {data["generated_at"]:%d-%m-%Y %H:%M} (America/Santiago) | Cuenta: {data["user"]} | Perfil: {data["role"]}'
    _put(ws["B4"],metadata)
    ws.row_dimensions[4].height=max(30,min(180,15*ceil(len(metadata)/max(50,sum(c[2] for c in columns)))))
    line="Filtros: "+"; ".join(data["filter_labels"])+(" | "+note if note else "")
    _put(ws["B5"],line)
    ws.row_dimensions[5].height=max(30,min(180,15*ceil(len(line)/max(50,sum(c[2] for c in columns)))))
    for index,(_,label,_,_) in enumerate(columns,2):
        cell=ws.cell(HEADER,index)
        _put(cell,label)
        cell.font=Font(name="Calibri",size=10,bold=True,color="FFFFFF")
        cell.fill=PatternFill("solid",fgColor=TEAL)
        cell.alignment=Alignment(vertical="center",wrap_text=True)
    ws.row_dimensions[HEADER].height=30
    ws.freeze_panes="C8"
    ws.print_title_rows=f"{HEADER}:{HEADER}"
    ws.sheet_properties.pageSetUpPr.fitToPage=True
    ws.page_setup.orientation="landscape"
    ws.page_setup.paperSize=ws.PAPERSIZE_A3 if len(columns)>10 else ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth=1
    ws.page_setup.fitToHeight=0
    ws.print_options.horizontalCentered=True
    ws.page_margins.left=ws.page_margins.right=0.25
    ws.oddFooter.center.text="GoClinical | Página &P de &N"
    ws.oddFooter.center.size=9
    return ws


def _rows(ws,columns,rows,table_id):
    for row_index,row in enumerate(rows,HEADER+1):
        height=18
        for col_index,(key,_,width,kind) in enumerate(columns,2):
            value=row.get(key)
            cell=ws.cell(row_index,col_index)
            _put(cell,value,kind)
            if row_index%2==0: cell.fill=PatternFill("solid",fgColor="F1F7F9")
            if isinstance(value,str): height=max(height,min(409,14*ceil(max(1,len(value))/(width*0.9))+5))
        ws.row_dimensions[row_index].height=height
    last=HEADER+len(rows)
    end=get_column_letter(len(columns)+1)
    ws.auto_filter.ref=f"B{HEADER}:{end}{max(last,HEADER)}"
    if rows:
        excel_table=Table(displayName="GCData"+str(table_id),ref=ws.auto_filter.ref)
        excel_table.tableStyleInfo=TableStyleInfo(name="TableStyleMedium2",showRowStripes=True,showColumnStripes=False)
        ws.add_table(excel_table)
    else:
        _put(ws.cell(HEADER+1,2),"Sin registros para los filtros aplicados.")
        ws.merge_cells(start_row=HEADER+1,start_column=2,end_row=HEADER+1,end_column=max(4,len(columns)+1))
        ws.row_dimensions[HEADER+1].height=30
    ws.print_area=f"B2:{get_column_letter(max(4,len(columns)+1))}{max(HEADER+1,last)}"


def _chart(source,title,column):
    chart=BarChart()
    chart.type="col"
    chart.title=title
    chart.y_axis.title="Atenciones" if column==3 else "CLP"
    chart.legend=None
    chart.width=15
    chart.height=7
    chart.add_data(Reference(source,min_col=column,min_row=HEADER,max_row=source.max_row),titles_from_data=True)
    chart.set_categories(Reference(source,min_col=2,min_row=HEADER+1,max_row=source.max_row))
    chart.series[0].graphicalProperties.solidFill=TEAL
    chart.series[0].graphicalProperties.line.solidFill=TEAL
    return chart


def create_workbook(data):
    wb=Workbook()
    wb.remove(wb.active)
    wb.properties.creator="GoClinical"
    wb.properties.title=data["title"]
    wb.properties.description="Informe de registros filtrados, generado por GoClinical. Importes en CLP."
    columns=[("label","Indicador",48,"text"),("value","Valor",23,"integer"),("unit","Unidad",20,"text")]
    summary=_base(wb,"Resumen",data["title"],columns,data,"; ".join(data["notes"]))
    _rows(summary,columns,data["metrics"],0)
    for row_index,row in enumerate(data["metrics"],HEADER+1):
        value=summary.cell(row_index,3)
        summary.cell(row_index,4).alignment=Alignment(vertical="top",wrap_text=True,indent=1)
        if row["unit"]=="%": value.number_format=FORMATS["percent"]
        elif row["unit"]=="CLP": value.number_format=FORMATS["money"]
        elif row["unit"]=="CLP calculado": value.number_format=FORMATS["money_decimal"]
        elif row["unit"]=="de 5": value.number_format=FORMATS["decimal"]
        if row["value"] is None: _put(value,"Sin evaluaciones")
    for index,section in enumerate(data["tables"],1):
        ws=_base(wb,section["key"],section["title"],section["columns"],data,section["note"])
        _rows(ws,section["columns"],section["rows"],index)
    # Los gráficos son objetos de Excel editables; sus series apuntan a las tablas.
    if data["analytics"]["summary"]["total"] and "Por estado" in wb.sheetnames and "Mensual" in wb.sheetnames:
        summary.add_chart(_chart(wb["Por estado"],"Atenciones por estado",3),"F7")
        summary.add_chart(_chart(wb["Mensual"],"Pagos por mes de atención",4),"F23")
        for col in range(6,16): summary.column_dimensions[get_column_letter(col)].width=9
        summary.print_area=f"B2:O{max(40,summary.max_row)}"
        summary.page_setup.fitToHeight=1
    wb.active=0
    output=BytesIO()
    wb.save(output)
    output.seek(0)
    return output
