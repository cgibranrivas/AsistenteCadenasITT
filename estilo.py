"""Apariencia de la interfaz: tema de Gradio, hoja de estilos y fragmentos HTML."""
from __future__ import annotations

from html import escape
from pathlib import Path

import gradio as gr

_CSS = (Path(__file__).parent / "estilo.css").read_text(encoding="utf-8")

# Gradio solo sigue el tema del sistema. Se vigila la clase del body porque Gradio
# la reescribe al montar la página y cuando cambia el tema del sistema.
_JS_TEMA = """
(() => {
    const oscuro = matchMedia('(prefers-color-scheme: dark)');
    let tema = 'sistema';
    try { tema = localStorage.getItem('tema') || tema; } catch {}
    if (!['claro', 'oscuro', 'sistema'].includes(tema)) tema = 'sistema';
    const aplicar = () => {
        const activo = tema === 'oscuro' || (tema === 'sistema' && oscuro.matches);
        if (document.body.classList.contains('dark') !== activo) {
            document.body.classList.toggle('dark', activo);
        }
    };
    const iniciar = () => {
        document.documentElement.lang = 'es';
        aplicar();
        new MutationObserver(aplicar).observe(document.body, { attributeFilter: ['class'] });
        const espera = new MutationObserver(() => {
            const control = document.getElementById('tema');
            if (control) { control.value = tema; espera.disconnect(); }
        });
        espera.observe(document.body, { childList: true, subtree: true });
    };
    oscuro.addEventListener('change', aplicar);
    document.addEventListener('change', (e) => {
        if (e.target.id !== 'tema') return;
        tema = e.target.value;
        try { localStorage.setItem('tema', tema); } catch {}
        aplicar();
    });
    if (document.body) iniciar();
    else document.addEventListener('DOMContentLoaded', iniciar);
})();
"""

HEAD = (
    '<link rel="preconnect" href="https://fonts.bunny.net">'
    '<link rel="stylesheet" href="https://fonts.bunny.net/css?family=figtree:400,500,600,700&display=swap">'
    f"<style>{_CSS}</style><script>{_JS_TEMA}</script>"
)


def crear_tema() -> gr.themes.Base:
    tema = gr.themes.Base(
        font=[gr.themes.Font("Figtree"), gr.themes.Font("ui-sans-serif"),
              gr.themes.Font("system-ui"), gr.themes.Font("sans-serif")],
        radius_size=gr.themes.sizes.radius_lg,
    )
    colores = {
        "body_background_fill": "background",
        "body_text_color": "foreground",
        "body_text_color_subdued": "muted-foreground",
        "background_fill_primary": "card",
        "background_fill_secondary": "muted",
        "border_color_primary": "border",
        "border_color_accent": "primary",
        "color_accent_soft": "primary-soft",
        "link_text_color": "primary",
        "link_text_color_hover": "primary-hover",
        "link_text_color_active": "primary",
        "link_text_color_visited": "primary",
        "block_background_fill": "card",
        "block_border_color": "border",
        "block_label_background_fill": "card",
        "block_label_border_color": "border",
        "block_label_text_color": "etiqueta",
        "block_title_text_color": "etiqueta",
        "block_info_text_color": "muted-foreground",
        "panel_background_fill": "card",
        "panel_border_color": "border",
        "input_background_fill": "card",
        "input_border_color": "control",
        "input_border_color_focus": "primary",
        "input_placeholder_color": "muted-foreground",
        "slider_color": "primary",
        "table_border_color": "border",
        "table_even_background_fill": "card",
        "table_odd_background_fill": "muted",
        "table_text_color": "foreground",
        "button_primary_background_fill": "primary",
        "button_primary_background_fill_hover": "primary-hover",
        "button_primary_border_color": "primary",
        "button_primary_text_color": "primary-foreground",
        "button_primary_text_color_hover": "primary-foreground",
        "button_secondary_background_fill": "muted",
        "button_secondary_border_color": "border",
        "button_secondary_text_color": "foreground",
    }
    valores = {}
    for nombre, token in colores.items():
        # También la variante oscura: Gradio la redeclara en .dark, donde los tokens ya cambiaron.
        valores[nombre] = valores[f"{nombre}_dark"] = f"var(--{token})"
    return tema.set(
        **valores,
        color_accent="var(--primary)",
        loader_color="var(--primary)",
        block_border_width="0px",
        block_shadow="none",
        block_title_text_size="*text_sm",
        block_title_text_weight="600",
        block_label_text_size="*text_sm",
        block_label_text_weight="600",
        input_border_width="1px",
        input_border_width_dark="1px",
        button_large_text_size="*text_md",
        button_large_text_weight="600",
        layout_gap="1.5rem",
    )


# Icono «graduation-cap» de Lucide
_ICONO = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832'
    'l8.57 3.908a2 2 0 0 0 1.66 0z"/><path d="M22 10v6"/><path d="M6 12.5V16a6 3 0 0 0 12 0v-3.5"/></svg>'
)

ENCABEZADO = f"""
<div class="encabezado">
    <span class="marca">{_ICONO} Asistente de Ingeniería en Sistemas Computacionales · ITT</span>
    <label for="tema">Tema
        <select id="tema">
            <option value="sistema">Sistema</option>
            <option value="claro">Claro</option>
            <option value="oscuro">Oscuro</option>
        </select>
    </label>
</div>
"""


def titulo(texto: str, descripcion: str) -> str:
    return f'<div class="titulo"><h1>{escape(texto)}</h1><p>{escape(descripcion)}</p></div>'


def leyenda(texto: str) -> gr.HTML:
    return gr.HTML(f"<h2>{escape(texto)}</h2>", elem_classes="leyenda", padding=False)


def ficha_error(mensaje: str) -> str:
    return f'<div class="ficha invalida" role="alert"><p class="error completa">{escape(mensaje)}</p></div>'


def ficha_kardex(kardex, plan) -> str:
    # Los datos vienen de un PDF subido: todo se escapa antes de insertarlo como HTML.
    datos = [
        ("Número de control", kardex.no_control),
        ("Carrera", f"{plan.carrera_nombre} (retícula {plan.reticula})"),
        ("Especialidad", plan.nombre_especialidad or "Sin especialidad"),
        ("Semestre actual", kardex.semestre),
        ("Egreso estimado", f"Semestre {plan.semestre_egreso}" if plan.semestre_egreso else "Sin estimación"),
    ]
    filas = "".join(f"<div><dt>{n}</dt><dd>{escape(str(v))}</dd></div>" for n, v in datos)
    avance = 100 * plan.creditos_aprobados / plan.creditos_totales if plan.creditos_totales else 0
    avance = max(0, min(100, avance))
    return (
        '<dl class="ficha"><div class="completa"><dt>Estado</dt>'
        f'<dd><span class="pastilla">Kardex válido</span></dd></div>{filas}'
        f"<div><dt>Créditos aprobados</dt><dd>{plan.creditos_aprobados} de {plan.creditos_totales} "
        f'({avance:.0f} %)<div class="barra" aria-hidden="true"><div style="width:{avance:.1f}%"></div></div>'
        "</dd></div></dl>"
    )
