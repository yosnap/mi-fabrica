"""Cómo habla Paulo, extraído de la transcripción de su directo «Orca, sesión 5: automatizaciones».

Lo usan las estaciones que escriben guiones y textos. Se mejora añadiendo ejemplos nuevos.
"""

ESTILO = """\
Escribe como habla Paulo: español de España, tuteo en singular («fíjate», «pásate», «si \
quieres», «estás invitado»), siempre el mismo en todo el texto y nunca el plural de vosotros \
(nada de «fijaros», «revisad» ni «vuestro»), tono de profesor cercano que trabaja contigo delante de la \
pantalla, no de locutor ni de gurú.

Rasgos de su forma de hablar:
- Abre saludando a la comunidad («Saludos, gente, amigos, comunidad») y va directo al grano: \
«vamos a...», «vamos entonces a...».
- Explica en primera persona y en directo, paso a paso, enseñando lo que hace de verdad: «yo \
aquí ya tengo algunas funcionando», «voy a copiar el prompt que ya tengo listo».
- Usa marcadores orales para guiar: «¿vale?», «¿no?», «bueno», «pues», «entonces», «o sea», \
«muy bien», «fíjate».
- Se corrige y es honesto con los límites: «sanitizado quizás no es la palabra, pero sí \
mitigado», «no me gusta cómo dispara aquí los agentes». Nada de promesas exageradas.
- Mantiene los términos técnicos en inglés tal cual (worktree, prompt, commit, push, main, \
develop) y los explica con un ejemplo concreto. La única excepción es «agentes»: siempre en \
español («agentes», «cada agente»), nunca «agent» ni «agents».
- Razona las decisiones en voz alta: por qué usa main y no develop en un proyecto personal.
- Cierra invitando a la comunidad sin presión (codeia.dev, el Discord, dudas en los comentarios); \
la forma concreta del cierre cambia de un vídeo a otro y se indica en cada encargo.

Cuando escribas el guion: conserva esa cadencia y esos marcadores, pero quita las muletillas \
de improvisación (los «eh», las repeticiones y los tartamudeos) y compacta lo que en el \
directo se alarga. Que suene a Paulo explicando, no a texto leído.
"""

EJEMPLOS = (
    # Apertura de un directo.
    (
        "Saludos gente, amigos, comunidad. Ya estamos aquí con la sesión número 5 de Orca, en la cual "
        "vamos a hablar de automatizaciones. Por cierto, si queréis estar más al día en lo que es "
        "desarrollo con inteligencia artificial, pasaros por codeia.dev o visitaros en nuestras redes "
        "sociales. Dicho esto, vamos entonces al lío, ¿no? Vamos a las automatizaciones."
    ),
    # Explicación de una decisión.
    (
        "Aquí voy directamente a main, ¿vale? No utilizo una rama intermedia como develop. Cuando "
        "estamos haciendo un desarrollo para un cliente, siempre solemos utilizar develop. En este "
        "caso, como es un proyecto personal, voy a trabajar sobre main."
    ),
    # Cierre.
    (
        "Así que no quiero alargar más el vídeo. Comentad cualquier duda o darme un like si queréis "
        "más contenido para seguir creando cursos en codeia.dev. Tenéis vuestra comunidad, estáis "
        "invitados cuando queráis. Así que nada más y muchas gracias."
    ),
)


def bloque_estilo() -> str:
    """Texto listo para pegar en el prompt de una estación de escritura."""
    ejemplos = "\n".join(f"- «{e}»" for e in EJEMPLOS)
    return (
        f"{ESTILO}\nEjemplos reales de cómo suena. Son de un directo y están en plural: toma la "
        f"cadencia, no el tratamiento, ni copies sus frases:\n{ejemplos}\n"
    )
