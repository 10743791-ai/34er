"""One-window launcher for the BloxBot local service and desktop app.

The HTTP service runs in a background thread in this same process. Closing the
desktop window shuts the service down, so users do not need a second console.
"""
import sys
from threading import Thread
import tkinter as tk
from tkinter import messagebox

from app import HOST, PORT, Handler, LocalServer
from bloxbot_desktop import BloxBotWindow


def main():
    try:
        server = LocalServer((HOST, PORT), Handler)
    except OSError as exc:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "BloxBot no pudo iniciar",
            "No se pudo abrir el servicio local en 127.0.0.1:8765.\n\n"
            "Puede que BloxBot ya esté abierto o que otro programa use ese puerto.\n\n"
            f"Detalle: {exc}",
        )
        root.destroy()
        return 1

    service_thread = Thread(
        target=server.serve_forever,
        name="BloxBot-local-service",
        daemon=True,
    )
    service_thread.start()

    try:
        root = tk.Tk()
        BloxBotWindow(root)
        root.mainloop()
    finally:
        server.shutdown()
        server.server_close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
