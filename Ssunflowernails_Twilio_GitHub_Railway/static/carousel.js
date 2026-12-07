
document.querySelectorAll('.public-carousel').forEach(root => {

    const track = root.querySelector('.carousel-track');

    const slides = [...track.children];

    // No activar el movimiento si hay una sola foto

    if (slides.length < 2) return;

    const position = root.querySelector('[data-position]');

    const pause = root.querySelector('[data-pause]');

    let index = 0;

    let paused = matchMedia(
        '(prefers-reduced-motion: reduce)'
    ).matches;

    let hovering = false;

    let focused = false;


    // CAMBIAR FOTOGRAFÍA

    function go(i) {

        index = (i + slides.length) % slides.length;

        track.scrollTo({

            left: slides[index].offsetLeft
                - slides[0].offsetLeft,

            behavior: matchMedia(
                '(prefers-reduced-motion: reduce)'
            ).matches ? 'instant' : 'smooth'

        });

        position.textContent =
            `${index + 1} / ${slides.length}`;

    }


    // BOTÓN ANTERIOR

    root.querySelector('[data-prev]').onclick = () => {

        go(index - 1);

    };


    // BOTÓN SIGUIENTE

    root.querySelector('[data-next]').onclick = () => {

        go(index + 1);

    };


    // ACTUALIZAR BOTÓN DE PAUSA

    function label() {

        pause.textContent = paused
            ? 'Reproducir'
            : 'Pausar';

        pause.setAttribute(

            'aria-label',

            paused
                ? 'Reproducir carrusel'
                : 'Pausar carrusel'

        );

    }


    pause.onclick = () => {

        paused = !paused;

        label();

    };

    label();


    // DETENER MOVIMIENTO AL PASAR EL CURSOR

    root.addEventListener('mouseenter', () => {

        hovering = true;

    });


    root.addEventListener('mouseleave', () => {

        hovering = false;

    });


    // ACCESIBILIDAD PARA TECLADO

    root.addEventListener('focusin', () => {

        focused = true;

    });


    root.addEventListener('focusout', e => {

        if (!root.contains(e.relatedTarget)) {

            focused = false;

        }

    });


    // DETECTAR DESLIZAMIENTO MANUAL

    track.addEventListener('scroll', () => {

        index = slides.reduce((best, slide, i) => {

            const actual = Math.abs(
                slide.offsetLeft
                - slides[0].offsetLeft
                - track.scrollLeft
            );

            const anterior = Math.abs(
                slides[best].offsetLeft
                - slides[0].offsetLeft
                - track.scrollLeft
            );

            return actual < anterior ? i : best;

        }, 0);

        position.textContent =
            `${index + 1} / ${slides.length}`;

    }, { passive: true });


    // CAMBIO AUTOMÁTICO CADA 5 SEGUNDOS

    setInterval(() => {

        if (
            !paused &&
            !hovering &&
            !focused &&
            !document.hidden
        ) {

            go(index + 1);

        }

    }, 5000);

});

