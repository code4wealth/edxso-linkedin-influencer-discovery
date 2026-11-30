import typer

app = typer.Typer(help="EDXSO discovery tools", no_args_is_help=True)


def _not_implemented(command: str) -> None:
    typer.echo(f"{command}: not implemented in the Step 0 scaffold.", err=True)
    raise typer.Exit(code=1)


@app.command()
def run() -> None:
    """Run discovery and ranking (stub)."""
    _not_implemented("run")


@app.command()
def export() -> None:
    """Export results (stub)."""
    _not_implemented("export")


@app.command("list-runs")
def list_runs() -> None:
    """List discovery runs (stub)."""
    _not_implemented("list-runs")


@app.command()
def purge() -> None:
    """Purge local run data (stub)."""
    _not_implemented("purge")


@app.command()
def audit() -> None:
    """Scan for prohibited data access (stub)."""
    _not_implemented("audit")
