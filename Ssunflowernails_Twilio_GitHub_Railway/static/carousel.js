// FASE 5 - Carrusel adaptable a varias fotografías
 document.querySelectorAll('.public-carousel').forEach(root => {
    const track = root.querySelector('.carousel-track');
    if (!track) return;
    const slides = Array.from(track.children);
    const controls = root.querySelector('.carousel-controls');
    if (slides.length < 2 || !controls) return;
    const position = root.querySelector('[data-position]');
    const pause = root.querySelector('[data-pause]');
    const prev = root.querySelector('[data-prev]');
    const next = root.querySelector('[data-next]');
    const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
    let paused = reducedMotion.matches;
    let hovering = false;
    let focused = false;
    let touching = false;
    let target = null;
    let scrollTimer;
    let lastInteraction = Date.now();

    // Solo posiciones alcanzables; evita atascarse al mostrar varias fotos.
    function stops() {
        const max = Math.max(0, track.scrollWidth - track.clientWidth);
        const first = slides[0].offsetLeft;
        const result = [];
        slides.forEach((slide, index) => {
            const x = Math.min(max, Math.max(0, slide.offsetLeft - first));
            if (!result.length || x - result[result.length - 1].x > 1) {
                result.push({x, index});
            }
        });
        return result;
    }
    function nearest(points, x) {
        return points.reduce((best, point, i) =>
            Math.abs(point.x - x) < Math.abs(points[best].x - x) ? i : best, 0);
    }
    function update() {
        const points = stops();
        controls.hidden = points.length < 2;
        const first = points[nearest(points, track.scrollLeft)].index;
        const start = track.getBoundingClientRect().left;
        const end = start + track.clientWidth;
        const visible = slides.map((slide, i) => ({i, r: slide.getBoundingClientRect()}))
            .filter(({r}) => Math.min(r.right, end) - Math.max(r.left, start) >= r.width * .5);
        const a = visible.length ? visible[0].i + 1 : first + 1;
        const b = visible.length ? visible[visible.length - 1].i + 1 : a;
        position.textContent = `${a === b ? a : a + '–' + b} / ${slides.length}`;
    }
    function move(direction) {
        const points = stops();
        if (points.length < 2) return;
        const current = nearest(points, target === null ? track.scrollLeft : target);
        const i = (current + direction + points.length) % points.length;
        target = points[i].x;
        track.scrollTo({left: target, behavior: reducedMotion.matches ? 'instant' : 'smooth'});
        clearTimeout(scrollTimer);
        scrollTimer = setTimeout(() => { target = null; update(); }, 350);
    }
    function label() {
        pause.textContent = paused ? 'Reproducir' : 'Pausar';
        pause.setAttribute('aria-label', paused ? 'Reproducir carrusel' : 'Pausar carrusel');
    }
    function interact() { lastInteraction = Date.now(); }
    prev.onclick = () => { interact(); move(-1); };
    next.onclick = () => { interact(); move(1); };
    pause.onclick = () => { paused = !paused; interact(); label(); };
    root.addEventListener('mouseenter', () => { hovering = true; });
    root.addEventListener('mouseleave', () => { hovering = false; interact(); });
    root.addEventListener('focusin', () => { focused = true; });
    root.addEventListener('focusout', e => { if (!root.contains(e.relatedTarget)) { focused = false; interact(); } });
    track.addEventListener('pointerdown', () => { touching = true; target = null; interact(); });
    window.addEventListener('pointerup', () => { if (touching) { touching = false; interact(); } });
    window.addEventListener('pointercancel', () => { if (touching) { touching = false; interact(); } });
    track.addEventListener('wheel', () => { target = null; interact(); }, {passive:true});
    track.addEventListener('keydown', e => {
        if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
            e.preventDefault(); interact(); move(e.key === 'ArrowRight' ? 1 : -1);
        }
    });
    track.addEventListener('scroll', () => {
        update(); clearTimeout(scrollTimer);
        scrollTimer = setTimeout(() => { target = null; update(); }, 180);
    }, {passive:true});
    if ('ResizeObserver' in window) new ResizeObserver(() => { target = null; update(); }).observe(track);
    else window.addEventListener('resize', update);
    reducedMotion.addEventListener?.('change', e => { if (e.matches) { paused = true; label(); } });
    label(); update();
    setInterval(() => {
        if (!paused && !hovering && !focused && !touching && !document.hidden &&
            !document.getElementById('image-lightbox')?.open && Date.now() - lastInteraction >= 5000) move(1);
    }, 5000);
});

// ======================================
// LIGHTBOX - VISOR DE IMÁGENES
// ======================================

(() => {

    const lightbox = document.getElementById(
        'image-lightbox'
    );

    const lightboxImage = document.getElementById(
        'lightbox-image'
    );

    const closeButton = document.getElementById(
        'lightbox-close'
    );

    if (!lightbox || !lightboxImage || !closeButton) {
        return;
    }

    let selectedImage = null;

    // SELECCIONAR FOTOGRAFÍAS DE LAS GALERÍAS

    const images = document.querySelectorAll(

        '.carousel-track img, ' +
        '#disenos-semanales .weekly-grid img'

    );


    // ABRIR FOTOGRAFÍA

    function openLightbox(image) {

        if (lightbox.open) return;

        selectedImage = image;

        lightboxImage.src =
            image.currentSrc || image.src;

        lightboxImage.alt =
            image.alt || 'Diseño de uñas';

        lightbox.showModal();

        document.body.classList.add(
            'lightbox-open'
        );

        closeButton.focus();

    }


    // CERRAR FOTOGRAFÍA

    function closeLightbox() {

        if (lightbox.open) {

            lightbox.close();

        }

    }


    // ACTIVAR TODAS LAS FOTOGRAFÍAS

    images.forEach(image => {

        image.tabIndex = 0;

        image.setAttribute('role', 'button');

        image.setAttribute(
            'aria-label',
            'Ampliar ' + image.alt
        );

        image.addEventListener('click', () => {

            openLightbox(image);

        });


        // ACCESIBILIDAD CON TECLADO

        image.addEventListener('keydown', event => {

            if (
                event.key === 'Enter' ||
                event.key === ' '
            ) {

                event.preventDefault();

                openLightbox(image);

            }

        });

    });


    // CERRAR CON LA X

    closeButton.addEventListener(

        'click',

        closeLightbox

    );


    // CERRAR AL PULSAR FUERA DE LA FOTO

    lightbox.addEventListener('click', event => {

        if (event.target === lightbox) {

            closeLightbox();

        }

    });


    // RESTAURAR LA PÁGINA AL CERRAR
    // INCLUYE EL CIERRE CON LA TECLA ESC

    lightbox.addEventListener('close', () => {

        document.body.classList.remove(
            'lightbox-open'
        );

        lightboxImage.removeAttribute('src');

        if (selectedImage) {

            selectedImage.focus({
                preventScroll: true
            });

        }

        selectedImage = null;

    });

})();

// FIN LIGHTBOX

