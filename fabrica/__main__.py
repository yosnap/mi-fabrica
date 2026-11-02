"""Punto de entrada: python -m fabrica <comando>."""

import typer

app = typer.Typer(help="Fábrica de contenido automática.")


@app.callback()
def principal() -> None:
    """Fábrica de contenido automática."""


@app.command()
def estado() -> None:
    """Muestra la versión y si la configuración mínima está presente."""
    from fabrica.settings import cargar

    ajustes = cargar()
    typer.echo("mi-fabrica 0.1.0")
    typer.echo(f"DATABASE_URL: {'definida' if ajustes.database_url else 'falta'}")
    typer.echo(f"ANTHROPIC_API_KEY: {'definida' if ajustes.anthropic_api_key else 'falta'}")


if __name__ == "__main__":
    app()
