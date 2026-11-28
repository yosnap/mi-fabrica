# Dirección de diseño del panel

Documento de dirección visual del panel (`fabrica/panel`). Cada decisión lleva su porqué.

## Carácter

Herramienta de trabajo diaria: sobria y legible. La información manda; la marca del perfil se nota en el acento, el
nombre y el logo, no en la decoración. Dials: energía 1, ritmo 2 (la portada jerarquiza, el resto es uniforme a
propósito), movimiento 1 (solo el cambio de estado al pasar el ratón).

## Decisiones

- **Tema claro por defecto, oscuro opcional.** Se lee con luz de día y no hay una razón de producto para un fijo
  oscuro. El oscuro sigue `prefers-color-scheme` y se fuerza con el conmutador Auto/Claro/Oscuro (enlaces a `/tema`,
  cookie `tema`, sin JavaScript). Ambos temas se comprueban en cada cambio.
- **Acento de la ficha del perfil.** `/p/<perfil>/marca.css` redefine `--acento` y `--sobre-acento` desde
  `[marca] color`. Sin marca se usa un verde azulado neutro. Los enlaces y el foco usan el color del texto, así que un
  acento claro nunca rompe el contraste; el acento solo se usa en pares fondo/texto (botón primario, pestaña activa).
- **Paleta:** neutros cálidos, un acento y cinco pares de estado (correcto, en espera, error, información, neutro), todos
  como variables y con contraste AA en los dos temas.
- **Tipografía:** titulares con una sans humanista del sistema (Avenir Next, Segoe UI Variable, Trebuchet) y cuerpo
  `system-ui`; no se descargan fuentes. Cifras tabulares en gastos y costes.
- **Radios:** 4 px en controles y 8 px en contenedores. La píldora es solo para las etiquetas de estado.
- **Estados con texto e icono**, nunca solo color (`✓ ✕ ! …`).
- **Navegación de cinco entradas:** Inicio, Por aprobar, Producción (Corridas, Publicaciones) y Mercado (Radar,
  Competidores, Piezas, Ideas, Señales) con subnavegación de grupo, y Ajustes. Todas llevan a páginas que existen.
- **Portada con jerarquía:** «Por aprobar» primero y con borde completo; salud (lista), gasto (barra de tope y tabla) y
  radar (tabla corta) con composiciones distintas, sin cuatro tarjetas iguales.
- **Sin cifras inventadas:** un dato que falta se dice con texto («Sin dato», «Sin tope definido»), nunca con raya.
- **Responsive hasta 360 px:** las tablas se desplazan dentro de su contenedor; los controles miden al menos 44 px.
- **Sin borde de acento a la izquierda** en ningún contenedor.
