/* Descargas con manejo de errores, sin abrir ventanas de impresión. */
(() => {
    'use strict';
    let preparing=false;
    function notice(message) {
        const node=document.getElementById('toast');
        if(!node) return;
        node.textContent=message;node.classList.add('show');
        clearTimeout(notice.timer);notice.timer=setTimeout(()=>node.classList.remove('show'),5000);
    }
    window.GoClinicalReports={
        paymentsButton() {
            return '<div class="report-actions"><a class="button secondary" data-report-download href="/api/admin/reports/export/?report=payments&format=xlsx">Exportar pagos a Excel</a></div>';
        },
    };
    document.addEventListener('click',async event=>{
        const link=event.target.closest('[data-report-download]');
        if(!link) return;
        event.preventDefault();
        if(link.getAttribute('aria-disabled')==='true') return;
        if(preparing) {notice('Ya estamos preparando un archivo. Espera a que termine.');return;}
        const url=new URL(link.href,window.location.origin);
        if(url.origin!==window.location.origin||url.pathname!=='/api/admin/reports/export/') return;
        const label=link.textContent;
        preparing=true;link.setAttribute('aria-busy','true');link.textContent='Generando…';
        try {
            const response=await fetch(url,{credentials:'same-origin',cache:'no-store'});
            if(!response.ok) {
                let payload;try{payload=await response.json();}catch{payload={};}
                throw new Error(payload.error||'No se pudo descargar el informe. Vuelve a iniciar sesión o inténtalo nuevamente.');
            }
            const type=response.headers.get('Content-Type')||'';
            if(!type.includes('application/pdf')&&!type.includes('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')) {
                throw new Error('El servidor no devolvió el archivo esperado. Vuelve a iniciar sesión e inténtalo nuevamente.');
            }
            const blob=await response.blob();
            const match=(response.headers.get('Content-Disposition')||'').match(/filename="?([^";]+)"?/i);
            const filename=match?match[1].replace(/[^a-zA-Z0-9_.-]/g,'_'):'goclinical_informe';
            const objectUrl=URL.createObjectURL(blob);
            const download=document.createElement('a');download.href=objectUrl;download.download=filename;download.hidden=true;
            document.body.appendChild(download);download.click();download.remove();
            setTimeout(()=>URL.revokeObjectURL(objectUrl),60000);
            notice('Informe descargado.');
        } catch(error) {notice(error.message||'No se pudo descargar el informe. Comprueba la conexión.');}
        finally {preparing=false;if(link.isConnected){link.textContent=label;link.removeAttribute('aria-busy');}}
    });
})();
