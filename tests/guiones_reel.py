"""Guion de reel por escenas válido, para los tests que necesitan uno."""

from fabrica.estaciones.reel import Elemento, TextoReel

TITULO = "¿Qué tareas puedes dejarle a un agente?"
CIERRE = (
    "¿Quieres más trucos y guías para usar Claude en tus desarrollos? "
    "Pásate por codeia.dev y únete a nuestra comunidad en Discord."
)


def _el(texto: str, cuando: str, **mas) -> dict:
    return {"texto": texto, "cuando": cuando, **mas}


def guion(
    caso: str = "Cuatro. Tú repasas la lista y el texto. Cinco. El envío real lo activas tú.",
) -> TextoReel:
    """Guion completo; `caso` sustituye el texto hablado de la segunda escena de pasos."""
    return TextoReel(
        titulo=TITULO,
        ganchos=[
            TITULO,
            "Un correo enviado no tiene vuelta atrás.",
            "Delegar a ciegas no es delegar.",
        ],
        escenas=[
            {"tipo": "gancho", "texto": TITULO},
            {
                "tipo": "lista",
                "rotulo": "Qué es",
                "titular": "Un *agente* no solo responde: hace el trabajo",
                "elementos": [
                    _el("Investiga un tema", "Investiga"),
                    _el("Escribe borradores", "escribe"),
                    _el("Renombra archivos", "renombra"),
                ],
                "texto": "Un agente es una IA que no solo responde: hace el trabajo. Investiga un "
                "tema, escribe borradores, renombra archivos o prepara los tests de una función.",
            },
            {
                "tipo": "tarjetas",
                "rotulo": "Pero no todo se le deja solo",
                "titular": "Hazte dos *preguntas*",
                "elementos": [
                    _el(
                        "¿La puedo *verificar*?",
                        "¿La puedo",
                        detalle="Si puedes",
                        etiqueta="delega",
                    ),
                    _el(
                        "¿La puedo *deshacer*?",
                        "¿La puedo",
                        detalle="Si no",
                        etiqueta="supervisa",
                        positivo=False,
                    ),
                ],
                "texto": "Pero no todo se le deja solo. Hazte dos preguntas. ¿La puedo verificar? "
                "Si puedes comprobar el resultado, delega. ¿La puedo deshacer? Si no hay vuelta "
                "atrás, supervisa.",
            },
            {
                "tipo": "titular",
                "rotulo": "Un caso real",
                "titular": "Avisar a tus clientes",
                "nota": "de un cambio de precio",
                "texto": "Un caso real: avisar a tus clientes de un cambio de precio.",
            },
            {
                "tipo": "pasos",
                "rotulo": "Lo hace el agente",
                "nota": "Todo eso lo puedes revisar",
                "elementos": [
                    _el("Saca la lista de clientes afectados", "Uno."),
                    _el("Redacta el correo", "Dos."),
                    _el("Monta el envío y lo prueba", "Tres."),
                ],
                "texto": "Uno. El agente saca la lista de clientes afectados. Dos. Redacta el "
                "correo. Tres. Monta el envío y lo prueba con tu dirección. Todo eso lo puedes "
                "revisar y corregir.",
            },
            {
                "tipo": "pasos",
                "rotulo": "Lo haces tú",
                "sello": "No se deshace",
                "elementos": [
                    _el("Repasas la lista y el texto", caso.split()[0], positivo=False),
                    _el("Activas el envío real", caso.split()[-1], positivo=False),
                ],
                "texto": caso,
            },
            {
                "tipo": "cifra",
                "rotulo": "Tu turno",
                "titular": "3",
                "nota": "tareas de tu *semana*",
                "texto": "Ahora elige tres tareas de tu semana y pásalas por las dos preguntas.",
            },
            {
                "tipo": "cierre",
                "para_ti": ["Delegas tareas a diario", "Quieres revisar antes de enviar"],
                "no_para_ti": ["Buscas un botón mágico"],
                "texto": CIERRE,
            },
        ],
    )


def guion_con_interfaz(ui: str = "calendario") -> TextoReel:
    """El guion completo con la escena «titular» convertida en tarjeta de interfaz y herramienta."""
    t = guion()
    t.herramienta = "Claude"
    t.publico = "Para quien programa con Claude"
    t.escenas[3] = t.escenas[3].model_copy(
        update={
            "tipo": "interfaz",
            "ui": ui,
            "nota": "",
            "elementos": [
                Elemento(**_el("Claude avisa", "avisar")),
                Elemento(**_el("Cita para el cambio", "cambio")),
            ],
        }
    )
    return t
