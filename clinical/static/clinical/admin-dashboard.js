/* Dashboard compartido por Inicio e Informes. No requiere librerías ni claves externas. */
(() => {
    'use strict';
    const boot = JSON.parse(document.getElementById('bootstrap').textContent);
    if (boot.user.role !== 'admin') return;
    const defaults = {date_from:'', date_to:'', professional:'', service:'', category:'', status:'', payment:'', q:''};
    const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    const number = value => new Intl.NumberFormat('es-CL', {maximumFractionDigits:1}).format(value);
    const money = value => new Intl.NumberFormat('es-CL', {style:'currency', currency:'CLP', maximumFractionDigits:0}).format(value);
    const dateLabel = value => new Date(value + 'T12:00:00').toLocaleDateString('es-CL', {day:'2-digit', month:'short', year:'numeric'});
    const percent = value => number(value) + ' %';
    let draft = {...defaults}, applied = {...defaults}, data = null, error = '', loading = false;
    let pageNumber = 1, pageSize = 10, sort = 'date_desc', trendMetric = 'total';
    let expanded = new Set(), requestId = 0, controller = null, lastLoaded = 0;
    const dirty = () => Object.keys(defaults).some(key => draft[key] !== applied[key]);
    const icons = {
        visits:'<rect x="4" y="5" width="16" height="16" rx="3"/><path d="M8 3v4m8-4v4M4 11h16m-12 4h3m3 0h2"/>',
        money:'<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M3 10h18m-13 5h3"/>',
        clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
        done:'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    };
    const icon = name => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]}</svg>`;
    const selected = (a,b) => String(a) === String(b) ? ' selected' : '';
    const chip = (label, kind='') => `<span class="dash-chip ${kind}">${escape(label)}</span>`;
    function query(filters=applied) {
        const params = new URLSearchParams();
        for (const [key,value] of Object.entries(filters)) if (value) params.set(key,value);
        params.set('sort', sort);
        params.set('page_size', pageSize);
        params.set('page', pageNumber);
        return params;
    }
    function filtersForm() {
        const options = data?.options || {professionals:[],services:[],categories:[],statuses:[],payments:[]};
        return `<section class="dash-panel dash-filters" aria-labelledby="dash-filters-title">
            <div class="dash-section-heading"><div><h2 id="dash-filters-title">Explora la actividad</h2><p>Combina filtros. El período corresponde a la fecha de atención.</p></div><span class="dash-caption">Importes en pesos chilenos</span></div>
            <form id="dash-filter-form"><fieldset ${loading?'disabled':''}><legend class="dash-sr-only">Filtros de atenciones</legend>
                <div class="dash-filter-grid">
                    <label>Desde<input type="date" name="date_from" data-dash-filter value="${escape(draft.date_from)}"></label>
                    <label>Hasta<input type="date" name="date_to" data-dash-filter value="${escape(draft.date_to)}"></label>
                    <label>Profesional<select name="professional" aria-label="Profesional" data-dash-filter><option value="">Todos los profesionales</option><option value="unassigned"${selected(draft.professional,'unassigned')}>Sin asignar</option>${options.professionals.map(p=>`<option value="${p.id}"${selected(draft.professional,p.id)}>${escape(p.name)}</option>`).join('')}</select></label>
                    <label>Servicio<select name="service" aria-label="Servicio" data-dash-filter><option value="">Todos los servicios</option>${options.services.map(s=>`<option value="${s.id}"${selected(draft.service,s.id)}>${escape(s.name)}${s.is_active?'':' (retirado)'}</option>`).join('')}</select></label>
                    <label>Categoría<select name="category" aria-label="Categoría" data-dash-filter><option value="">Todas las categorías</option>${options.categories.map(s=>`<option${selected(draft.category,s)}>${escape(s)}</option>`).join('')}</select></label>
                    <label>Estado de atención<select name="status" aria-label="Estado de atención" data-dash-filter><option value="">Todos los estados</option>${options.statuses.map(s=>`<option${selected(draft.status,s)}>${escape(s)}</option>`).join('')}</select></label>
                    <label>Estado de pago<select name="payment" aria-label="Estado de pago" data-dash-filter><option value="">Todos los pagos</option>${options.payments.map(p=>`<option value="${p.id}"${selected(draft.payment,p.id)}>${escape(p.name)}</option>`).join('')}</select></label>
                    <label>Buscar<input type="search" name="q" maxlength="100" data-dash-filter placeholder="Folio, paciente o nombre…" value="${escape(draft.q)}"></label>
                </div>
                <div class="dash-filter-footer"><div class="dash-presets" aria-label="Períodos rápidos">${[['all','Todo el historial'],['today','Hoy'],['week','Últimos 7 días'],['month','Este mes']].map(([id,label])=>`<button type="button" data-dash-action="period" data-value="${id}">${label}</button>`).join('')}</div>
                <div class="dash-actions"><button type="button" class="button secondary" data-dash-action="clear">Limpiar filtros</button><button class="button" type="submit">Aplicar filtros</button></div></div>
            </fieldset></form>
            <p id="dash-filter-note" class="dash-caption" role="status">${dirty()?'Hay filtros sin aplicar. Los resultados corresponden a la última consulta.':'Todos los indicadores y tablas usan los filtros aplicados.'}</p>
        </section>`;
    }
    function appliedChips() {
        const labels = [];
        if (applied.date_from || applied.date_to) labels.push(`${applied.date_from?dateLabel(applied.date_from):'Desde el inicio'} → ${applied.date_to?dateLabel(applied.date_to):'Sin fecha final'}`);
        if (applied.professional) labels.push(applied.professional==='unassigned'?'Sin asignar':data.options.professionals.find(p=>String(p.id)===applied.professional)?.name);
        if (applied.service) labels.push(data.options.services.find(s=>String(s.id)===applied.service)?.name);
        if (applied.category) labels.push(applied.category);
        if (applied.status) labels.push(applied.status);
        if (applied.payment) labels.push(data.options.payments.find(p=>p.id===applied.payment)?.name);
        if (applied.q) labels.push(`Búsqueda: ${applied.q}`);
        return labels.length ? labels.filter(Boolean).map(x=>chip(x)).join('') : chip('Todo el historial');
    }
    function metric(label, value, description, symbol, style='') {
        return `<article class="dash-metric ${style}"><div class="dash-metric-top"><span>${label}</span><i>${icon(symbol)}</i></div><strong>${value}</strong><p>${description}</p></article>`;
    }
    function summary() {
        const s = data.summary;
        return `<div class="dash-result-line"><h2>${number(s.total)} ${s.total===1?'atención encontrada':'atenciones encontradas'}</h2><div class="dash-chips" aria-label="Filtros aplicados">${appliedChips()}</div></div>
        <div class="dash-metrics">
            ${metric('Atenciones',number(s.total),`${number(s.in_progress)} en camino o en atención`,'visits')}
            ${metric('Pagos confirmados',money(s.collected),`${number(s.paid_count)} pagos · Promedio ${money(s.average_ticket)}`,'money','dash-metric-highlight')}
            ${metric('Por cobrar',money(s.outstanding),'Atenciones no canceladas sin pago confirmado','clock')}
            ${metric('Finalizadas',number(s.finished),`${percent(s.completion_rate)} de las atenciones del filtro`,'done')}
        </div>
        <div class="dash-facts"><div><b>${number(s.patients)}</b><span>Pacientes en los resultados</span></div><div><b>${number(s.professionals)}</b><span>Profesionales con atenciones</span></div><div><b>${number(s.minutes / 60)} h</b><span>Duración total sin canceladas</span></div><div><b>${s.rating===null?'Sin evaluaciones':number(s.rating)+' / 5'}</b><span>${number(s.review_count)} ${s.review_count===1?'evaluación aprobada':'evaluaciones aprobadas'}</span></div></div>
        <p class="dash-caption dash-accounting-note">Los importes usan el precio guardado en cada reserva. Los pagos confirmados incluyen atenciones canceladas pagadas; no equivalen a ingresos netos ni descuentan devoluciones.</p>`;
    }
    function trend() {
        const values = data.trend;
        const max = Math.max(1,...values.map(x=>x[trendMetric]));
        return `<section class="dash-panel"><div class="dash-section-heading"><div><h2>Evolución mensual</h2><p>Meses con registros según la fecha de atención.</p></div><div class="dash-toggle" aria-label="Medida del gráfico">${[['total','Atenciones'],['collected','Pagos']].map(([id,label])=>`<button type="button" data-dash-action="trend" data-value="${id}" aria-pressed="${trendMetric===id}">${label}</button>`).join('')}</div></div>
            ${values.length?`<div class="dash-chart-scroll" tabindex="0" role="region" aria-label="Gráfico mensual. Cada barra indica su valor."><div class="dash-chart" style="--months:${values.length}">${values.map(row=>{
                const label = new Date(row.month+'-15T12:00:00').toLocaleDateString('es-CL',{month:'short',year:'2-digit'});
                const value = trendMetric==='collected'?money(row.collected):number(row.total);
                return `<div class="dash-chart-column" title="${escape(label)}: ${row.total} atenciones · ${money(row.collected)} confirmados"><b>${value}</b><div class="dash-chart-track"><span style="height:${Math.max(0,Math.round(row[trendMetric]/max*100))}%"></span></div><small>${escape(label)}</small></div>`;
            }).join('')}</div></div>`:'<div class="dash-empty">No hay actividad para graficar con estos filtros.</div>'}
        </section>`;
    }
    function statuses() {
        const total = data.summary.total;
        return `<section class="dash-panel"><div class="dash-section-heading"><div><h2>Estado de las atenciones</h2><p>Selecciona un estado para filtrar el panel.</p></div></div><div class="dash-status-list">${data.statuses.map((row,i)=>`<button type="button" data-dash-action="status" data-value="${escape(row.name)}" class="dash-status-row"><span><i class="dash-dot dash-color-${i}"></i>${escape(row.name)}<b>${number(row.total)} <small>${percent(total?row.total*100/total:0)}</small></b></span><span class="dash-status-track"><i class="dash-color-${i}" style="width:${total?row.total*100/total:0}%"></i></span></button>`).join('')}</div><p class="dash-caption">Tasa de cancelación: <strong>${percent(data.summary.cancellation_rate)}</strong> del total filtrado.</p></section>`;
    }
    function alerts() {
        const s = data.summary;
        return `<section class="dash-alerts" aria-labelledby="dash-alerts-title"><div class="dash-section-heading"><div><h2 id="dash-alerts-title">Seguimiento operativo</h2><p>Estas cifras también respetan los filtros aplicados.</p></div></div><div class="dash-alert-grid">
            <div><strong>${s.today}</strong><b>Atenciones activas de hoy</b><span>Confirmadas, en camino o en atención.</span></div>
            <div class="${s.overdue?'dash-alert-warning':''}"><strong>${s.overdue}</strong><b>Fecha pasada sin cerrar</b><span>Revisa la atención antes de actualizar su estado.</span></div>
            <div class="${s.unassigned?'dash-alert-warning':''}"><strong>${s.unassigned}</strong><b>Activas sin profesional</b><button type="button" data-dash-action="professional" data-value="unassigned">Filtrar sin asignar →</button></div>
            <div class="${s.paid_cancelled?'dash-alert-warning':''}"><strong>${s.paid_cancelled}</strong><b>Canceladas con pago</b><span>${money(s.paid_cancelled_amount)} · Revisión de devolución.</span><button type="button" data-dash-action="paid-cancelled">Revisar atenciones →</button></div>
        </div></section>`;
    }
    function ranking(kind) {
        const people = kind==='professional';
        const rows = people?data.professionals:data.services;
        const visible = expanded.has(kind)?rows:rows.slice(0,5);
        const max = Math.max(1,...rows.map(row=>row.total));
        return `<section class="dash-panel"><div class="dash-section-heading"><div><h2>${people?'Actividad por profesional':'Servicios solicitados'}</h2><p>${people?'Atenciones, resultados y evaluación aprobada.':'Incluye el historial de servicios retirados.'}</p></div></div>
            <p class="dash-scroll-hint">Desliza la tabla para ver todas las columnas.</p>
            <div class="dash-table-scroll"><table class="dash-ranking"><caption class="dash-sr-only">${people?'Comparativa de profesionales':'Comparativa de servicios'} del filtro aplicado</caption><thead><tr><th scope="col">${people?'Profesional':'Servicio'}</th><th scope="col">Total / finalizadas</th><th scope="col">Pagos confirmados</th>${people?'<th scope="col">Nota</th>':''}</tr></thead><tbody>${visible.map(row=>`<tr><td><button type="button" data-dash-action="${kind}" data-value="${row.id??'unassigned'}">${escape(row.name)}</button><span class="dash-mini-track"><i style="width:${row.total/max*100}%"></i></span></td><td><strong>${number(row.total)}</strong> / ${number(row.finished)}<small>${row.cancelled} ${row.cancelled===1?'cancelada':'canceladas'}</small></td><td>${money(row.collected)}</td>${people?`<td>${row.rating===null?'—':number(row.rating)+' / 5'}</td>`:''}</tr>`).join('')||`<tr><td colspan="${people?4:3}" class="dash-empty">No hay registros con estos filtros.</td></tr>`}</tbody></table></div>
            ${rows.length>5?`<button type="button" class="dash-link dash-expand" data-dash-action="expand" data-value="${kind}" aria-expanded="${expanded.has(kind)}">${expanded.has(kind)?'Mostrar los primeros 5':`Ver todos (${rows.length})`}</button>`:''}
            <p class="dash-caption">Selecciona un nombre para consultar sus atenciones.</p>
        </section>`;
    }
    function table() {
        const p = data.pagination;
        const first = p.total?(p.page-1)*p.page_size+1:0;
        const last = Math.min(p.page*p.page_size,p.total);
        return `<section class="dash-panel dash-records" aria-labelledby="dash-records-title"><div class="dash-section-heading"><div><h2 id="dash-records-title">Detalle de atenciones</h2><p>Todos los resultados del filtro, con su precio histórico.</p></div><div class="dash-table-controls"><label>Ordenar<select id="dash-sort" aria-label="Ordenar"${loading?' disabled':''}>${[['date_desc','Fecha: más reciente'],['date_asc','Fecha: más antigua'],['price_desc','Mayor precio'],['price_asc','Menor precio']].map(([id,label])=>`<option value="${id}"${selected(sort,id)}>${label}</option>`).join('')}</select></label><label>Por página<select id="dash-page-size" aria-label="Por página"${loading?' disabled':''}>${[10,25,50,100].map(n=>`<option${selected(pageSize,n)}>${n}</option>`).join('')}</select></label></div></div>
            <p class="dash-scroll-hint">Desliza la tabla para ver todas las columnas.</p>
            <div class="dash-table-scroll" tabindex="0" role="region" aria-label="Detalle de atenciones; desplaza horizontalmente para ver todas las columnas"><table><caption class="dash-sr-only">Atenciones filtradas</caption><thead><tr><th scope="col">Folio / fecha</th><th scope="col">Servicio</th><th scope="col">Paciente</th><th scope="col">Profesional</th><th scope="col">Atención</th><th scope="col">Pago</th><th scope="col">Precio CLP</th><th scope="col"><span class="dash-sr-only">Acciones</span></th></tr></thead><tbody>${data.records.map(row=>`<tr><td><strong>${escape(row.code)}</strong><small>${dateLabel(row.date)} · ${row.time}</small></td><td>${escape(row.service)}<small>${escape(row.category)}${row.service_active?'':' · Retirado'}</small></td><td>${escape(row.patient)}</td><td>${escape(row.professional)}</td><td>${chip(row.status,row.status==='Cancelada'?'dash-chip-red':row.status==='Finalizada'?'dash-chip-green':'')}</td><td>${chip(row.payment_label,row.payment==='paid'?'dash-chip-green':row.payment==='pending'?'dash-chip-amber':'dash-chip-red')}</td><td class="dash-nowrap">${money(row.price)}</td><td><button type="button" class="dash-link" data-dash-action="detail" data-value="${row.id}" aria-label="Ver detalle de ${row.code}">Ver detalle</button></td></tr>`).join('')||'<tr><td colspan="8" class="dash-empty">No encontramos atenciones. Cambia el período o limpia los filtros para ampliar la consulta.</td></tr>'}</tbody></table></div>
            <div class="dash-pagination"><span role="status">${first}–${last} de ${number(p.total)} atenciones</span><div><button type="button" data-dash-action="page" data-value="${p.page-1}" ${loading||p.page<=1?'disabled':''}>← Anterior</button><span>Página ${p.page} de ${p.pages}</span><button type="button" data-dash-action="page" data-value="${p.page+1}" ${loading||p.page>=p.pages?'disabled':''}>Siguiente →</button></div></div>
        </section>`;
    }
    function overview() {
        const o = data.overview;
        return `<section class="dash-panel dash-overview"><div class="dash-section-heading"><div><h2>Operación general</h2><p>Resumen del espacio de GoClinical. Estas cifras no cambian con los filtros de atenciones.</p></div></div><div class="dash-overview-grid"><a href="#cuentas"><b>${o.accounts}</b><span>Cuentas registradas</span></a><a href="#clientes"><b>${o.patients}</b><span>Cuentas de pacientes</span></a><a href="#cuentas"><b>${o.professionals}</b><span>Profesionales habilitados</span></a><a href="#cuentas"><b>${o.applications_pending}</b><span>Postulaciones pendientes →</span></a><a href="#comentarios"><b>${o.reviews_pending}</b><span>Comentarios por moderar →</span></a></div></section>`;
    }
    function contents() {
        return `${filtersForm()}${error?`<div class="dash-error" role="alert"><strong>No se pudo actualizar el dashboard.</strong> ${escape(error)} ${data?'Se conservan los resultados de la última consulta correcta.':''}<button type="button" data-dash-action="retry">Reintentar</button></div>`:''}
        <div id="dash-loading" class="dash-caption" role="status" aria-live="polite">${loading?'Consultando los registros…':data?'Última actualización: '+new Date(data.updated_at).toLocaleString('es-CL'):''}</div>
        ${data?`<div class="dash-data" aria-busy="${loading}">${summary()}<div class="dash-chart-grid">${trend()}${statuses()}</div>${alerts()}<div class="dash-ranking-grid">${ranking('professional')}${ranking('service')}</div>${table()}${overview()}</div>`:!loading&&!error?'<div class="dash-empty">Preparando la consulta…</div>':''}`;
    }
    function paint() {
        const panel = document.getElementById('dash-panel-content');
        if (panel) panel.innerHTML = contents();
        document.querySelectorAll('[data-dash-export]').forEach(link=>{
            const params=query();
            const format=link.dataset.dashExport||'csv';
            if(format==='csv'){params.set('download','csv');link.href='/api/admin/dashboard/?'+params;}
            else{params.set('report',format==='pdf'?'dashboard':'payments');params.set('format',format);link.href='/api/admin/reports/export/?'+params;}
            link.setAttribute('aria-disabled',String(!data||loading||dirty()));
            link.title=dirty()?'Aplica los filtros antes de descargar.':'Descargar todos los resultados filtrados.';
        });
    }
    async function load(resetPage=false) {
        if (resetPage) pageNumber=1;
        const filters = {...draft};
        const id = ++requestId;
        controller?.abort();controller=new AbortController();
        loading=true;error='';paint();
        try {
            const response = await fetch('/api/admin/dashboard/?'+query(filters),{credentials:'same-origin',cache:'no-store',signal:controller.signal});
            let payload;
            try {payload = await response.json();} catch {throw new Error('El servidor no respondió correctamente. Vuelve a iniciar sesión o inténtalo nuevamente.');}
            if (!response.ok) {if ([401,403].includes(response.status)) data=null;throw new Error(payload.error||'No se pudo consultar la información.');}
            if (id!==requestId) return;
            data=payload;applied={...payload.filters};draft={...applied};pageNumber=data.pagination.page;lastLoaded=Date.now();
        } catch (err) {
            if (err.name==='AbortError'||id!==requestId) return;
            error=err.message==='Failed to fetch'?'Revisa la conexión e inténtalo nuevamente.':err.message;
        } finally {if(id===requestId){loading=false;paint();}}
    }
    function showDetail(id) {
        const row = data?.records.find(item=>item.id===Number(id));
        if (!row) return;
        const modal = document.getElementById('modal');
        document.getElementById('dialogContent').innerHTML=`<div class="modalhead"><h2 id="dash-modal-title">Atención ${escape(row.code)}</h2><button type="button" class="close" data-action="close" aria-label="Cerrar ventana">×</button></div><p>${escape(row.service)}</p><div class="summary">${[['Paciente',row.patient],['Profesional',row.professional],['Fecha',dateLabel(row.date)+' · '+row.time],['Dirección',row.address],['Estado',row.status],['Pago',row.payment_label],['Precio histórico',money(row.price)],['Duración',row.duration+' minutos']].map(([label,value])=>`<div><span>${label}</span><b>${escape(value)}</b></div>`).join('')}</div>${row.patient_notice?`<p>${escape(row.patient_notice)}</p>`:''}${row.status==='Cancelada'&&row.payment==='paid'?'<p>Esta atención requiere revisión administrativa de devolución. La cancelación no genera un reembolso automático.</p>':''}<div class="modalfoot"><button class="button" type="button" data-action="close">Cerrar</button></div>`;
        modal.setAttribute('aria-labelledby','dash-modal-title');modal.showModal();
    }
    function period(value) {
        const today = data?.today;
        if(!today) return;
        draft.date_from='';draft.date_to='';
        if(value!=='all') {
            draft.date_to=today;
            if(value==='today') draft.date_from=today;
            if(value==='month') draft.date_from=today.slice(0,7)+'-01';
            if(value==='week') {const d=new Date(today+'T12:00:00');d.setDate(d.getDate()-6);draft.date_from=[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');}
        }
        load(true);
    }
    document.addEventListener('input',event=>{
        if(!event.target.matches('[data-dash-filter]')) return;
        draft[event.target.name]=event.target.value;
        const note=document.getElementById('dash-filter-note');
        if(note) note.textContent=dirty()?'Hay filtros sin aplicar. Los resultados corresponden a la última consulta.':'Todos los indicadores y tablas usan los filtros aplicados.';
        document.querySelectorAll('[data-dash-export]').forEach(link=>link.setAttribute('aria-disabled',String(dirty()||loading||!data)));
    });
    document.addEventListener('submit',event=>{if(event.target.id==='dash-filter-form'){event.preventDefault();load(true);}});
    document.addEventListener('change',event=>{
        if(event.target.id==='dash-sort') {sort=event.target.value;load(true);}
        if(event.target.id==='dash-page-size') {pageSize=Number(event.target.value);load(true);}
    });
    document.addEventListener('click',event=>{
        const exportLink=event.target.closest('[data-dash-export]');
        if(exportLink&&(!data||loading||dirty())) {event.preventDefault();return;}
        const button=event.target.closest('[data-dash-action]');
        if(!button||loading) return;
        const value=button.dataset.value;
        switch(button.dataset.dashAction) {
            case 'refresh': case 'retry': load();break;
            case 'clear': draft={...defaults};load(true);break;
            case 'period': period(value);break;
            case 'professional': draft.professional=value;load(true);break;
            case 'service': draft.service=value;load(true);break;
            case 'status': draft.status=value;load(true);break;
            case 'paid-cancelled': draft.status='Cancelada';draft.payment='paid';load(true);break;
            case 'page': pageNumber=Number(value);load();break;
            case 'trend': trendMetric=value;paint();break;
            case 'expand': expanded.has(value)?expanded.delete(value):expanded.add(value);paint();break;
            case 'detail': showDetail(value);break;
        }
    });
    function refreshIfStale() {
        const panel=document.getElementById('dash-panel-content');
        if(!panel||loading||dirty()||Date.now()-lastLoaded<60000||document.visibilityState==='hidden'||panel.contains(document.activeElement)||document.querySelector('dialog[open]')) return;
        load();
    }
    window.GoClinicalAdminDashboard={
        render(section='inicio') {return `<div class="gc-dashboard"><div class="dash-heading"><div><div class="eyebrow">ADMINISTRACIÓN · GOCLINICAL</div><h1>${section==='reportes'?'Informes y estadísticas':'Dashboard de administración'}</h1><p>La operación de GoClinical, en una sola vista.</p></div><div class="dash-actions"><button type="button" class="button secondary" data-dash-action="refresh">Actualizar</button><a class="button secondary" href="#" data-dash-export="csv" aria-disabled="true">Exportar CSV ↓</a><a class="button" href="#" data-dash-export="pdf" data-report-download aria-disabled="true">Exportar PDF</a><a class="button" href="#" data-dash-export="xlsx" data-report-download aria-disabled="true">Exportar pagos a Excel</a></div></div><div id="dash-panel-content">${contents()}</div></div>`;},
        mount() {if(!document.getElementById('dash-panel-content'))return;paint();if(!data&&!loading&&!error)load();else refreshIfStale();},
        refreshIfStale,
    };
    setInterval(refreshIfStale,60000);
})();
