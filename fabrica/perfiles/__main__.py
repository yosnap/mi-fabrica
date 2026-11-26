"""Órdenes del perfil: `python -m fabrica.perfiles sugerir|pendientes|aprobar N [N…]`."""

import sys

from fabrica.perfiles import ficha, sugerencias


def main(argv: list[str]) -> int:
    orden, resto = (argv[0], argv[1:]) if argv else ("", [])
    if orden == "sugerir":
        from fabrica.llm.clientes import crear_cliente
        from fabrica.settings import cargar, modelo_para

        ajustes = cargar()
        _, llm = crear_cliente(ajustes)
        nuevas = sugerencias.sugerir(llm, modelo_para("razonamiento", ajustes))
        print(f"{len(nuevas)} hechos sugeridos nuevos para {ficha.activo()}.")
        orden = "pendientes"
    if orden == "pendientes":
        for n, h in enumerate(sugerencias.pendientes_de(), 1):
            print(f"{n}. {h}")
        return 0
    if orden == "aprobar" and resto and all(r.isdigit() for r in resto):
        for h in sugerencias.aprobar([int(r) for r in resto]):
            print(f"Aprobado: {h}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
