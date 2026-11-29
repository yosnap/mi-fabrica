# Dirección de diseño del panel

Documento de dirección visual del panel (`fabrica/panel`). Cada decisión lleva su porqué.

## Carácter

Herramienta de trabajo diaria: sobria y legible. La información manda; la marca del perfil se nota en el acento, el
nombre y el logo, no en la decoración. Dials: energía 1, ritmo 2 (la portada jerarquiza, el resto es uniforme a
propósito), movimiento 1 (solo el cambio de estado al pasar el ratón).

## Decisiones

- **Tema claro por defecto, oscuro opcional.** Se lee con luz de día y no hay una razón de producto para un fijo
  oscuro. El oscuro sigue `prefers-color-scheme` y se fuerza con el conmutador Auto/Claro/Oscuro (enlaces a `/tema`,
  cookie `tema`, sin JavaScript). Los dos temas salen de los mismos tokens con `light-dark()` y `color-scheme`, así que
  la paleta oscura no se duplica. Ambos temas se comprueban en cada cambio.
- **Acento de la ficha del perfil.** `/p/<perfil>/marca.css` redefine `--acento` y `--sobre-acento` desde
  `[marca] color`. Sin marca se usa un verde azulado neutro. Los enlaces y el foco usan el color del texto, así que un
  acento claro nunca rompe el contraste; el acento solo se usa en pares fondo/texto (botón primario, pestaña activa).
- **Paleta:** neutros cálidos, un acento y cinco pares de estado (correcto, en espera, error, información, neutro), todos
  como variables y con contraste AA en los dos temas.
- **Tipografía:** titulares con una sans humanista del sistema (Avenir Next, Segoe UI Variable, Trebuchet) y cuerpo
  `system-ui`; no se descargan fuentes. Cifras tabulares en gastos y costes. Un paso por papel: título 1,75 rem, bloque
  1,25, subtítulo 1, prosa 1,0625 (máx. 68ch), cuerpo 1, dato 0,9375, nota 0,8125 y mono 0,875. El paso «dato» separa
  los metadatos de las notas de ayuda; antes había tres tamaños para el mismo papel.
- **Escala cerrada de espaciado:** `--e1`…`--e6` (4/8/12/16/24/40 px). 4 separa icono y texto; 8 va dentro de una fila;
  12 entre filas de una lista; 16 entre bloques de un plano; 24 de relleno de tarjeta; 40 entre planos.
- **Radios:** 4 px en controles y 8 px en contenedores. La píldora es solo para las etiquetas de estado.
- **Estados con texto e icono**, nunca solo color (`✓ ✕ ! …`). Las malas noticias («Sin latido», «no superado») son
  etiquetas de estado, no gris de nota al pie.
- **Navegación de cinco entradas:** Inicio, Por aprobar, Producción (Corridas, Publicaciones) y Mercado (Radar,
  Competidores, Piezas, Ideas, Señales) con subnavegación de grupo, y Ajustes. Todas llevan a páginas que existen.
- **La ficha es una mesa de revisión.** Abre con una banda de veredicto sin caja (estado, control de calidad, coste y
  qué falta) y sigue en planos: artefactos, guion, imágenes, publicaciones y contabilidad. Entre planos, filete de 1 px
  con 40 px arriba y 16 abajo; dentro, 24 entre bloques y 12 dentro de un bloque. «Qué falta» se deriva de artefactos,
  guion y textos, no se escribe a mano. El vídeo se revisa a tamaño real (16:9, máximo 880 px y 70vh), no en miniatura.
- **La guía se hojea dentro de la ficha.** El PDF se sirve `inline` y se enmarca en un visor de alto cómodo; con
  `?descargar=1` se baja con su nombre. La respuesta del PDF lleva su propia CSP `frame-ancestors 'self'` porque el visor
  del navegador enmarca el propio fichero; el resto del panel mantiene `frame-ancestors 'none'`. Sin PDF no se pinta
  el visor, y el fallback del `<object>` deja abrir o descargar el fichero si el navegador no lo pinta.
- **Una sola caja.** Las tablas dentro de una tarjeta o de un plano no repiten borde ni fondo: la caja es la tarjeta.
  Las tablas sueltas (listas) sí llevan la suya con radio 8.
- **Tablas:** un solo estilo, cabecera en `--superficie-2`, primera columna como `th`, números a la derecha con cifras
  tabulares. En móvil, dos patrones y solo dos: lista apilada (corridas y radar; título, estado a la derecha y los datos
  en una segunda línea) y desplazamiento con sombra de borde para las tablas numéricas cortas (gasto y coste).
- **La lista de corridas enseña el tema, no el identificador.** El tema es el `th` de la fila, la fecha va corta
  («29 nov») y el id queda en mono apagado debajo. El identificador de máquina se lee solo cuando hace falta.
- **Portada con jerarquía:** «Por aprobar» primero y con borde completo; si no hay nada pendiente se reduce a una línea
  y la página abre por Gasto. Gasto a 8 columnas, salud a 4 sin estirarse (`align-self: start`) y radar a 12 con tres
  piezas y el «por qué» recortado a dos líneas. El `h1` de la portada es solo para lectores de pantalla.
- **Sin cifras inventadas:** un dato que falta se dice con texto («Sin dato», «Sin tope definido»), nunca con raya.
- **Responsive hasta 360 px:** la navegación principal es una fila con desplazamiento horizontal; las tablas se
  desplazan dentro de su contenedor o se apilan; los controles miden al menos 44 px. Nada desborda la página.
- **Rojo de error solo para lo que destruye.** Cambiar de modo en Ajustes usa el botón suave: es reversible.
- **Sin borde de acento a la izquierda** en ningún contenedor.
