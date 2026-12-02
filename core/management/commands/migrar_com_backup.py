"""Aplica as migrações, copiando o banco SQLite antes se houver alguma pendente (D31).

Cópia em <pasta do banco>/backups/<nome>_antes_<migrações>_<data-hora>.sqlite3. Nada é apagado.
Em produção (PostgreSQL) o backup é o do provedor; o comando só avisa.
"""
import shutil
from datetime import datetime
from pathlib import Path

from django.core.management import BaseCommand, call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


class Command(BaseCommand):
    help = "Faz cópia de segurança do banco e aplica as migrações pendentes."

    def handle(self, *args, **options):
        executor = MigrationExecutor(connection)
        pendentes = executor.migration_plan(executor.loader.graph.leaf_nodes())
        if not pendentes:
            self.stdout.write("Banco em dia: nenhuma migração pendente.")
            return
        nomes = [f"{m.app_label}.{m.name}" for m, _ in pendentes]
        if connection.vendor == "sqlite":
            origem = Path(connection.settings_dict["NAME"])
            if origem.exists() and origem.stat().st_size > 0:  # banco novo e vazio não precisa de cópia
                pasta = origem.parent / "backups"
                pasta.mkdir(exist_ok=True)
                rotulo = nomes[-1].replace(".", "-")[:60]
                destino = pasta / f"{origem.stem}_antes_{rotulo}_{datetime.now():%Y%m%d-%H%M%S}.sqlite3"
                connection.close()
                shutil.copy2(origem, destino)
                self.stdout.write(f"Cópia de segurança: {destino}")
        else:
            self.stdout.write("Banco PostgreSQL: confirme o backup do provedor antes de seguir.")
        self.stdout.write(f"Aplicando {len(nomes)} migração(ões): {', '.join(nomes)}")
        call_command("migrate", interactive=False, verbosity=1)
