(() => {
    'use strict';
    const form = document.querySelector('#agenda form.booking');
    if (!form) return;
    const d = form.querySelector('#day'), h = form.querySelector('#hour');
    const panels = [...form.querySelectorAll('[data-booking-step]')];
    const progress = form.querySelector('.booking-progress');
    const summary = form.querySelector('.booking-summary');
    const submit = form.querySelector('[type="submit"]');
    let step = 0, requestId = 0, loading = false;
    function show(i, focus = true) {
        step = i;
        panels.forEach((p, n) => { p.hidden = n !== i; });
        [...progress.children].forEach((li, n) => {
            li.classList.toggle('is-current', n === i);
            li.classList.toggle('is-complete', n < i);
            if (n === i) li.setAttribute('aria-current', 'step');
            else li.removeAttribute('aria-current');
            li.querySelector('span').textContent = n < i ? '✓' : String(n+1);
        });
        if (i === 2) {
            for (const el of summary.querySelectorAll('[data-summary]')) {
                const key = el.dataset.summary;
                const value = form.elements.namedItem(key).value;
                el.textContent = key === 'day' ? value.split('-').reverse().join('/') : value;
            }
        }
        if (focus) panels[i].querySelector('h3').focus();
    }
    function validate(i) {
        if (i === 0 && loading) return false;
        for (const field of panels[i].querySelectorAll('input,select,textarea')) {
            if (!field.checkValidity()) { field.reportValidity(); return false; }
        }
        return true;
    }
    async function loadSlots() {
        const id = ++requestId, date = d.value;
        loading = true;
        h.replaceChildren(new Option(date ? 'Cargando…' : 'Elige una fecha', ''));
        try {
            if (!date) return;
            const r = await fetch('/slots?day=' + encodeURIComponent(date), {cache:'no-store'});
            if (!r.ok) throw new Error('slots');
            if (id !== requestId) return;
            const minDay = r.headers.get('X-Booking-Min-Day');
            if (minDay) d.min = minDay;
            const maxDay = r.headers.get('X-Booking-Max-Day');
            if (maxDay) d.max = maxDay;
            if (!d.checkValidity()) {
                h.replaceChildren(new Option('Elige una fecha con al menos dos días de anticipación', ''));
                return;
            }
            const slots = await r.json();
            if (!Array.isArray(slots)) throw new Error('slots');
            if (id !== requestId) return;
            h.replaceChildren(new Option(slots.length ? 'Selecciona un horario' : 'Sin horarios disponibles', ''));
            slots.forEach(x => h.add(new Option(x,x)));
        } catch (e) {
            if (id === requestId) h.replaceChildren(new Option('Error, vuelve a seleccionar la fecha', ''));
        } finally { if (id === requestId) loading = false; }
    }
    d.addEventListener('change', loadSlots);
    async function refreshDateLimits() {
        try {
            const r = await fetch('/slots?day=', {cache:'no-store'});
            if (!r.ok) return;
            const minDay = r.headers.get('X-Booking-Min-Day');
            const maxDay = r.headers.get('X-Booking-Max-Day');
            if (minDay && minDay > d.min) d.min = minDay;
            if (maxDay && maxDay > d.max) d.max = maxDay;
            if (d.value && !d.checkValidity()) {
                ++requestId;
                loading = false;
                d.value = '';
                h.replaceChildren(new Option('Elige una fecha con al menos dos días de anticipación', ''));
                show(0, false);
            }
        } catch (_) { /* El servidor vuelve a validar al reservar. */ }
    }
    window.addEventListener('focus', refreshDateLimits);
    document.addEventListener('visibilitychange', () => {
        if (!document.hidden) refreshDateLimits();
    });
    setInterval(() => { if (!document.hidden) refreshDateLimits(); }, 30000);

    const receipt = form.elements.namedItem('receipt');
    receipt.addEventListener('change', () => {
        const file = receipt.files[0];
        receipt.setCustomValidity(file && file.size > 8*1024*1024 ? 'El comprobante no puede superar 8 MB.' : '');
    });
    // Mantener un único formulario: no deshabilitar campos de pasos ocultos.
    form.querySelectorAll('[data-next]').forEach(btn => btn.addEventListener('click', () => {
        if (validate(step)) show(step+1);
    }));
    form.querySelectorAll('[data-back]').forEach(btn => btn.addEventListener('click', () => show(step-1)));
    let submitting = false;
    form.addEventListener('submit', async e => {
        if (step < 2) { e.preventDefault(); if (validate(step)) show(step+1); return; }
        for (let i=0;i<panels.length;i++) {
            if (loading && i===0) { e.preventDefault(); show(0); return; }
            const invalid = [...panels[i].querySelectorAll('input,select,textarea')].find(f => !f.checkValidity());
            if (invalid) { e.preventDefault(); show(i); invalid.reportValidity(); return; }
        }
        e.preventDefault();
        if (submit.disabled || submitting) return;
        submitting = true;
        submit.disabled = true;
        const date = d.value, hour = h.value;
        let sent = false;
        try {
            const r = await fetch('/slots?day=' + encodeURIComponent(date), {cache:'no-store'});
            if (!r.ok) throw new Error('slots');
            const slots = await r.json();
            if (!Array.isArray(slots)) throw new Error('slots');
            if (date !== d.value || hour !== h.value || !slots.includes(hour)) {
                show(0);
                await loadSlots();
                alert('El horario ya no está disponible o no cumple la anticipación mínima de dos días calendario. Elige otro horario.');
                return;
            }
            if (step !== 2 || [...form.elements].some(f => !f.checkValidity())) return;
            HTMLFormElement.prototype.submit.call(form);
            sent = true;
        } catch (err) {
            alert('No pudimos verificar el horario. Intenta nuevamente.');
        } finally {
            if (!sent) { submitting = false; submit.disabled = false; }
        }
    });
    // Validación manual para poder revelar un campo inválido de un paso oculto.
    form.noValidate = true;
    progress.hidden = false;
    summary.hidden = false;
    form.querySelectorAll('.booking-navigation').forEach(el => el.hidden = false);
    form.classList.add('booking-wizard');
    show(0, false);
    if (d.value) loadSlots();
    // Referencias y copia de datos bancarios (lógica original).
const refs = document.getElementById('references'), preview = document.getElementById('reference-preview'), status = document.getElementById('reference-status');
        let selected = [], urls = [];
        function updateRefs(files) {
            const accepted = files.filter(f => ['image/jpeg','image/png','image/webp'].includes(f.type) && f.size <= 8*1024*1024);
            selected = accepted.slice(0,5); const dt = new DataTransfer(); selected.forEach(f=>dt.items.add(f)); refs.files=dt.files;
            urls.forEach(URL.revokeObjectURL); urls=[]; preview.replaceChildren();
            selected.forEach((f,i)=>{const wrap=document.createElement('div'), img=document.createElement('img'), btn=document.createElement('button'); const u=URL.createObjectURL(f); urls.push(u); img.src=u; img.alt='Referencia '+(i+1); btn.type='button'; btn.textContent='Quitar'; btn.onclick=()=>updateRefs(selected.filter((_,j)=>j!==i)); wrap.append(img,btn);preview.append(wrap);});
            status.textContent=files.length>selected.length?'Máximo 5 imágenes válidas de hasta 8 MB.':'';
        }
        document.getElementById('add-reference').addEventListener('click',()=>refs.click());
        refs.addEventListener('change',()=>updateRefs([...selected,...refs.files]));
        document.getElementById('reference-box').addEventListener('paste',e=>{const files=[...e.clipboardData.files].filter(f=>f.type.startsWith('image/'));if(files.length){e.preventDefault();updateRefs([...selected,...files]);}});
        document.getElementById('copy-bank').onclick=async()=>{try{await navigator.clipboard.writeText(document.querySelector('.transfer-card dl').innerText);document.getElementById('copy-result').textContent=' Datos copiados.';}catch{document.getElementById('copy-result').textContent=' Selecciona y copia los datos manualmente.';}};
})();
