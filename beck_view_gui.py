"""Beck-View GUI - Oberfläche zum Starten und Stoppen von Beck-View-Digitize.

tkinter/ttk mit optionalem Theme aus dem Paket ttkthemes (pip install ttkthemes).
Der Subprozess wird in einem Hintergrund-Thread gelesen, die Ausgabe gelangt
über eine Queue in die GUI.

Darstellung: Menü "Darstellung" -> Automatisch (folgt dem System), Hell, Dunkel.
Im Modus "Automatisch" wird der Dark-Mode von macOS, Windows und Linux
(GNOME/KDE) erkannt und das Theme bei Änderung zur Laufzeit umgeschaltet.
"""

import json
import platform
import queue
import signal
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

try:
    from ttkthemes import ThemedTk  # pip install ttkthemes
except ImportError:  # GUI läuft auch ohne das Paket (dann mit Standard-Theme)
    ThemedTk = None

# Themes aus ttkthemes. Weitere Kandidaten:
#   hell:   "arc", "breeze", "adapta", "yaru", "plastik", "clearlooks", "blue"
#   dunkel: "equilux", "black", "radiance"
LIGHT_THEME = "blue"
DARK_THEME = "equilux"

THEME_MODES = ("auto", "light", "dark")
THEME_POLL_MS = 10_000  # so oft wird im Modus "Automatisch" das System abgefragt
SETTINGS_FILE = Path.home() / ".beck-view-gui.json"

APP_DIR = Path(__file__).resolve().parent
BECK_VIEW_FONT = ("Helvetica", 14)
IS_WINDOWS = platform.system() == "Windows"

DIGITIZE_PATH = Path.home().joinpath(
    "PycharmProjects",
    "beck-view-digitalize",
    "digitize.cmd" if IS_WINDOWS else "beck-view-digitize",
)
DEFAULT_OUTPUT_DIR = Path("~", "Filme").expanduser()


# ---------------------------------------------------------------------- settings
def load_settings() -> dict:
    """Liest ~/.beck-view-gui.json."""
    path = SETTINGS_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(settings: dict) -> str | None:
    """Schreibt die Einstellungen. Liefert None bei Erfolg, sonst die Fehlermeldung."""
    try:
        SETTINGS_FILE.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as e:
        return str(e)
    return None


def valid_int(value, low: int, high: int) -> int | None:
    """Der Wert, wenn er eine ganze Zahl im Bereich low..high ist, sonst None (Default bleibt)."""
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        return None
    return value


# ------------------------------------------------------------ dark mode detection
def _run(command: list[str]) -> str:
    """Führt ein Kommando aus und liefert stdout (klein geschrieben) oder ''."""
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip().lower()


def detect_system_dark_mode() -> bool:
    """True, wenn das Betriebssystem aktuell den dunklen Modus verwendet.

    macOS:   `defaults read -g AppleInterfaceStyle` liefert "Dark" (sonst Fehler/leer).
             Das gilt auch für die Einstellung "Automatisch" (Dunkel ab Abend).
    Windows: Registry HKCU\\...\\Themes\\Personalize\\AppsUseLightTheme (0 = dunkel).
    Linux:   GNOME/GTK per gsettings (color-scheme, sonst Namen des GTK-Themes),
             KDE Plasma per kreadconfig (Name des Farbschemas).
    Lässt sich nichts ermitteln, wird "hell" angenommen.
    """
    system = platform.system()

    if system == "Darwin":
        return _run(["defaults", "read", "-g", "AppleInterfaceStyle"]) == "dark"

    if system == "Windows":
        try:
            import winreg
            key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
        except OSError:
            return False

    # Linux / BSD
    scheme = _run(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"])
    if "prefer-dark" in scheme:
        return True
    if "prefer-light" in scheme:
        return False
    gtk_theme = _run(["gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"])
    if gtk_theme:
        return "dark" in gtk_theme
    for tool in ("kreadconfig6", "kreadconfig5"):
        color_scheme = _run([tool, "--group", "General", "--key", "ColorScheme"])
        if color_scheme:
            return "dark" in color_scheme
    return False


def resolve_theme_name(mode: str) -> str:
    if mode == "dark":
        return DARK_THEME
    if mode == "light":
        return LIGHT_THEME
    return DARK_THEME if detect_system_dark_mode() else LIGHT_THEME


# ------------------------------------------------------------------------ helpers
def find_asset(name: str) -> Path | None:
    """Sucht eine Ressource (Logo, Icon) neben dem Skript und im aktuellen Arbeitsverzeichnis."""
    for folder in (APP_DIR, Path.cwd()):
        candidate = folder / name
        if candidate.is_file():
            return candidate
    return None


BaseWindow = ThemedTk if ThemedTk is not None else tk.Tk


def themed_text_colors() -> dict:
    """Farben für klassische tk-Widgets (Text), damit sie zum aktiven ttk-Theme passen."""
    style = ttk.Style()
    background = style.lookup("TEntry", "fieldbackground") or style.lookup("TFrame", "background") or "white"
    foreground = style.lookup("TEntry", "foreground") or style.lookup("TLabel", "foreground") or "black"
    return {"background": background, "foreground": foreground, "insertbackground": foreground}


class ToolTip:
    """Einfacher Tooltip für beliebige Widgets."""

    def __init__(self, widget: tk.Widget, text: str):
        self.widget = widget
        self.text = text
        self.tip: tk.Toplevel | None = None
        widget.bind("<Enter>", self.show, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def show(self, _event=None):
        if self.tip:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        # Außen ein Rahmen (1 px Rand), innen ein Label mit Abstand zum Rand.
        # Der Abstand wird in Millimetern angegeben und so von Tk passend zur
        # Bildschirmauflösung umgerechnet (feste Pixelwerte wirken auf
        # hochauflösenden Displays kaum sichtbar).
        pad_x = round(self.widget.winfo_fpixels("4m"))
        pad_y = round(self.widget.winfo_fpixels("2.5m"))
        border = tk.Frame(self.tip, background="black", padx=1, pady=1)
        border.pack()
        tk.Label(border, text=self.text, justify="left", background="#ffffe0",
                 foreground="black", font=("Helvetica", 11), wraplength=420,
                 borderwidth=0).pack(padx=0, pady=0, ipadx=pad_x, ipady=pad_y)

    def hide(self, _event=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


class FrameOutputDirectory(ttk.Labelframe):
    def __init__(self, master):
        super().__init__(master, text="Zielordner für digitalisierte Bilder",
                         borderwidth=3, relief=tk.SOLID)

        self.path_var = tk.StringVar(value=str(DEFAULT_OUTPUT_DIR))

        self.directory_label = ttk.Label(self, text="Ausgabeverzeichnis", font=BECK_VIEW_FONT)
        self.directory_label.grid(row=0, column=0, padx=10, pady=10, sticky=tk.EW)

        self.directory_path = ttk.Entry(self, font=BECK_VIEW_FONT, takefocus=False,
                                        textvariable=self.path_var, state="readonly")
        self.directory_path.grid(row=0, column=1, pady=10, sticky=tk.EW)

        self.directory_button = ttk.Button(self, text="Auswählen",
                                           style="beck-view-gui.TButton",
                                           command=self.directory_button_callback)
        self.directory_button.grid(row=0, column=2, padx=10)
        ToolTip(self.directory_button,
                "Öffnet den Dialog zur Auswahl des Zielordners, in dem die "
                "digitalisierten Bilder abgelegt werden.")

        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_columnconfigure(2, weight=0)

    def directory_button_callback(self):
        initial = self.path_var.get()
        if not Path(initial).is_dir():
            initial = str(DEFAULT_OUTPUT_DIR if DEFAULT_OUTPUT_DIR.is_dir() else Path.home())
        path = filedialog.askdirectory(title="Ablageverzeichnis für digitalisierte Bilder",
                                       initialdir=initial, mustexist=False)
        if path:  # Abbruch des Dialogs lässt den bisherigen Wert unverändert
            self.path_var.set(str(Path(path)))

    def get(self) -> str:
        return self.path_var.get()

    def get_settings(self) -> dict:
        return {"output_dir": self.get()}

    def apply_settings(self, settings: dict) -> None:
        path = settings.get("output_dir")
        if isinstance(path, str) and path.strip():
            self.path_var.set(path)


class TechnicalAttributes(ttk.Labelframe):
    def __init__(self, master):
        super().__init__(master, text="Performance-Tuning", borderwidth=3, relief=tk.SOLID)

        self.batch_var = tk.IntVar(value=5)

        self.batch_label = ttk.Label(self, font=BECK_VIEW_FONT,
                                     text="Anzahl Bilder, die jedem Prozess übergeben werden")
        self.batch_label.grid(row=0, column=0, padx=(10, 0), pady=10, sticky=tk.EW)

        self.batch = ttk.Spinbox(self, font=BECK_VIEW_FONT, from_=1, to=99,
                                 textvariable=self.batch_var, state="readonly")
        self.batch.grid(row=0, column=1, padx=10, pady=10, sticky=tk.EW)
        ToolTip(self.batch,
                "Anzahl Bilder, die in einem `Paket` parallel verarbeitet werden. "
                "Beeinflusst die Verarbeitungsgeschwindigkeit.\nWertebereich 1 bis 99.")

        self.grid_columnconfigure(2, weight=1)

    def get(self) -> str:
        return str(self.batch_var.get())

    def get_settings(self) -> dict:
        return {"chunk_size": self.batch_var.get()}

    def apply_settings(self, settings: dict) -> None:
        value = valid_int(settings.get("chunk_size"), 1, 99)
        if value is not None:
            self.batch_var.set(value)


class Preferences(ttk.Labelframe):
    FILM_RESOLUTIONS = [
        "1600 x 1200",
        "1920 x 1080",
        "2048 x 1536",
        "2592 x 1944",
        "3840 x 2160",
    ]
    FRAME_COUNTS = [
        "3600 (15-m-Kassette)",
        "7200 (30-m-Kassette)",
        "14400 (60-m-Kassette)",
        "21800 (90-m-Kassette)",
        "43600 (180-m-Kassette)",
        "60000 (250-m-Kassette)",
    ]
    CAMERA_FPS = [
        "30 Bilder/Sekunde",
        "60 Bilder/Sekunde",
        "120 Bilder/Sekunde",
    ]

    def __init__(self, master):
        super().__init__(master, text="Einstellungen", borderwidth=3, relief=tk.SOLID)

        # Logo oben links (fehlt die Datei, läuft die GUI trotzdem)
        self.logo = None
        logo_file = find_asset("beck-view-logo.png")
        if logo_file:
            self.logo = tk.PhotoImage(file=str(logo_file))  # Referenz halten, sonst wird das Bild gelöscht
            self.logo_label = ttk.Label(self, image=self.logo)
            self.logo_label.grid(row=0, column=0, rowspan=3, padx=(10, 0), pady=(0, 0), sticky=tk.EW)
        else:
            print("Logo 'beck-view-logo.png' nicht gefunden "
                  f"(gesucht in {APP_DIR} und {Path.cwd()})", file=sys.stderr)

        self.panel = ttk.Frame(self, borderwidth=3)
        self.panel.grid(row=0, column=1, rowspan=2, columnspan=4, sticky=tk.NSEW)

        # Gerätenummer
        self.device_id = tk.IntVar(value=0)
        ttk.Label(self.panel, font=BECK_VIEW_FONT, text="Gerätenummer der Kamera").grid(
            row=0, column=0, padx=10, pady=10, sticky=tk.EW)
        self.device = ttk.Spinbox(self.panel, font=BECK_VIEW_FONT, from_=0, to=9, wrap=True,
                                  textvariable=self.device_id, state="readonly")
        self.device.grid(row=0, column=1, padx=(0, 10), pady=10, sticky=tk.EW)
        ToolTip(self.device, "Vom System vergebene Geräte-Id.\nZulässiger Wertebereich ist 0 bis 9.")

        # Auflösung
        ttk.Label(self.panel, font=BECK_VIEW_FONT, text="Auflösung").grid(
            row=1, column=0, padx=10, pady=10, sticky=tk.EW)
        self.film_resolution = ttk.Combobox(self.panel, font=BECK_VIEW_FONT,
                                            values=self.FILM_RESOLUTIONS, state="readonly")
        self.film_resolution.grid(row=1, column=1, padx=(0, 10), pady=10, sticky=tk.EW)
        self.film_resolution.current(1)
        ToolTip(self.film_resolution, "Auflösung in horizontaler und vertikaler Richtung.")

        # Maximale Bildanzahl
        ttk.Label(self.panel, font=BECK_VIEW_FONT, text="Maximale Anzahl Bilder").grid(
            row=2, column=0, padx=10, pady=10, sticky=tk.EW)
        self.frame_counter = ttk.Combobox(self.panel, font=BECK_VIEW_FONT,
                                          values=self.FRAME_COUNTS, state="readonly")
        self.frame_counter.grid(row=2, column=1, padx=(0, 10), pady=5, sticky=tk.EW)
        self.frame_counter.current(3)
        ToolTip(self.frame_counter,
                "Notbremse - beendet die Digitalisierung spätestens bei Erreichen "
                "der ausgewählten Anzahl Bilder.")

        # Belichtungsreihe
        self.exposure_bracketing = tk.BooleanVar(value=False)
        self.exposure_bracketing_checkbutton = ttk.Checkbutton(
            self.panel, text="Belichtungsreihe aktivieren (experimentel)",
            onvalue=True, offvalue=False, variable=self.exposure_bracketing,
            padding="5 10", style="beck-view-gui.TCheckbutton")
        self.exposure_bracketing_checkbutton.grid(row=0, column=2, padx=(30, 0), pady=10, sticky=tk.EW)
        ToolTip(self.exposure_bracketing_checkbutton,
                "Belichtungsreihe aktivieren (Exposure Bracketing) - in Arbeit")

        # Bilder pro Sekunde
        self.projector_fps_value = tk.IntVar(value=18)

        self.projector_fps_label = ttk.Label(self.panel, font=BECK_VIEW_FONT, text="Projektor (BpS)")
        self.projector_fps_label.grid(row=1, column=2, padx=30, pady=10, sticky=tk.W)

        self.projector_fps = ttk.Spinbox(self.panel, font=BECK_VIEW_FONT, from_=3, to=30, wrap=True,
                                         textvariable=self.projector_fps_value, state="readonly")
        self.projector_fps.grid(row=1, column=2, padx=(0, 10), pady=10, sticky=tk.E)
        ToolTip(self.projector_fps, "Bilder pro Sekunde mit der der Projektor läuft. "
                                    "Das ist unabhängig von der Aufnahmegeschwindigkeit der Kamera.")

        # Bilder pro Sekunde
        self.camera_fps_value = tk.IntVar(value=30)

        self.camera_fps_label = ttk.Label(self.panel, font=BECK_VIEW_FONT, text="Kamera (BpS)")
        self.camera_fps_label.grid(row=2, column=2, padx=30, pady=10, sticky=tk.W)

        self.camera_fps = ttk.Spinbox(self.panel, font=BECK_VIEW_FONT, from_=30, to=120, wrap=True,
                                      textvariable=self.camera_fps_value, state="readonly")
        self.camera_fps.grid(row=2, column=2, padx=(0, 10), pady=10, sticky=tk.E)
        ToolTip(self.camera_fps, "Bilder pro Sekunde mit der die Kamera arbeitet. "
                                 "Das ist unabhängig von der Aufnahmegeschwindigkeit des Projektors.")

        # Nur unter Windows: DirectShow-Einstellungsdialog
        self.display_menu = tk.BooleanVar(value=False)
        if IS_WINDOWS:
            self.display_menu_checkbutton = ttk.Checkbutton(
                self.panel, text="Einstellungsfenster anzeigen",
                onvalue=True, offvalue=False, variable=self.display_menu,
                padding="5 10", style="beck-view-gui.TCheckbutton")
            self.display_menu_checkbutton.grid(row=3, column=2, padx=(30, 0), pady=10, sticky=tk.EW)
            ToolTip(self.display_menu_checkbutton,
                    "Unter Windows separaten Dialog mit den Konfigurationsparametern der "
                    "Kamera anzeigen (DirectShow). Ansonsten wird unter Windows das "
                    "MS Media Foundation API verwendet.")

        for col, weight in enumerate((0, 0, 2, 2)):
            self.grid_columnconfigure(col, weight=weight)

    def comboboxes(self) -> tuple[ttk.Combobox, ...]:
        return self.film_resolution, self.frame_counter, self.camera_fps, self.projector_fps

    def get_settings(self) -> dict:
        settings = {
            "device": self.device_id.get(),
            "resolution": self.film_resolution.get(),
            "max_frames": int(self.frame_counter.get().split()[0]),
            "bracketing": bool(self.exposure_bracketing.get()),
            "projector_fps": self.projector_fps_value.get(),
            "camera_fps": self.camera_fps_value.get(),
        }
        if IS_WINDOWS:
            settings["show_menu"] = bool(self.display_menu.get())
        return settings

    def apply_settings(self, settings: dict) -> None:
        """Übernimmt gespeicherte Werte; fehlende oder ungültige Einträge lassen den Default stehen."""
        device = valid_int(settings.get("device"), 0, 9)
        if device is not None:
            self.device_id.set(device)

        resolution = settings.get("resolution")
        if isinstance(resolution, str) and resolution in self.FILM_RESOLUTIONS:
            self.film_resolution.set(resolution)

        max_frames = settings.get("max_frames")
        for label in self.FRAME_COUNTS:  # Eintrag der Form "21800 (90-m-Kassette)"
            if label.split()[0] == str(max_frames):
                self.frame_counter.set(label)
                break

        if isinstance(settings.get("bracketing"), bool):
            self.exposure_bracketing.set(settings["bracketing"])

        projector_fps = valid_int(settings.get("projector_fps"), 3, 30)
        if projector_fps is not None:
            self.projector_fps_value.set(projector_fps)

        camera_fps = valid_int(settings.get("camera_fps"), 30, 120)
        if camera_fps is not None:
            self.camera_fps_value.set(camera_fps)

        if IS_WINDOWS and isinstance(settings.get("show_menu"), bool):
            self.display_menu.set(settings["show_menu"])


class SubprocessOutput(ttk.Labelframe):
    def __init__(self, master):
        super().__init__(master, text="Ausgabe `Beck-View-Digitize`", borderwidth=3, relief=tk.SOLID)

        self.text_output = ScrolledText(self, height=10, font=BECK_VIEW_FONT, wrap=tk.WORD,
                                        takefocus=False, state="disabled",
                                        **themed_text_colors())
        self.text_output.grid(row=0, column=0, padx=10, pady=10, sticky=tk.NSEW)

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

    def append(self, text: str):
        self.text_output.configure(state="normal")
        self.text_output.insert(tk.END, text)
        self.text_output.see(tk.END)
        self.text_output.configure(state="disabled")

    def refresh_colors(self):
        """Nach einem Theme-Wechsel: klassisches tk-Widget an das ttk-Theme anpassen."""
        self.text_output.configure(**themed_text_colors())


class MainMenu(tk.Menu):
    MODE_LABELS = (
        ("auto", "Automatisch (System folgen)"),
        ("light", "Hell"),
        ("dark", "Dunkel"),
    )

    def __init__(self, app: "Application"):
        super().__init__(app)
        self.app = app

        file_menu = tk.Menu(self, tearoff=False)
        file_menu.add_command(label="Neues Projekt")
        file_menu.add_command(label="Letzte Projekte")
        file_menu.add_command(label="Projekt schließen")
        file_menu.add_command(label="Alle Projekte schließen")
        file_menu.add_command(label="Projekt umbenennen")
        file_menu.add_separator()
        file_menu.add_command(label="Beenden", command=app.on_closing)
        self.add_cascade(label="Datei", menu=file_menu, underline=0)

        # Darstellung: ohne ttkthemes sind die Einträge deaktiviert
        view_menu = tk.Menu(self, tearoff=False)
        state = "normal" if ThemedTk is not None else "disabled"
        for mode, label in self.MODE_LABELS:
            view_menu.add_radiobutton(label=label, value=mode, variable=app.theme_mode,
                                      command=app.on_theme_mode_changed, state=state)
        self.add_cascade(label="Darstellung", menu=view_menu, underline=0)

        # Konfiguration: Einstellungen nach ~/.beck-view-gui.json schreiben bzw. von dort laden
        config_menu = tk.Menu(self, tearoff=False)
        config_menu.add_command(label="Aktuelle Einstellungen speichern",
                                command=app.save_configuration)
        config_menu.add_command(label="Gespeicherte Einstellungen laden",
                                command=app.load_configuration)
        self.add_cascade(label="Konfiguration", menu=config_menu, underline=0)

        window_menu = tk.Menu(self, tearoff=False)
        window_menu.add_command(label="Normal", command=self.normal)
        window_menu.add_command(label="Vollbild", command=self.maximize)
        window_menu.add_command(label="Minimiert", command=lambda: self.app.iconify())
        self.add_cascade(label="Fenster", menu=window_menu, underline=0)

    def maximize(self):
        try:
            self.app.state("zoomed")  # Windows, macOS
        except tk.TclError:
            self.app.attributes("-zoomed", True)  # Linux (X11)

    def normal(self):
        try:
            self.app.state("normal")
            self.app.attributes("-zoomed", False)
        except tk.TclError:
            pass


class GroupLayout(ttk.Frame):
    MAX_LINES_PER_TICK = 200

    def __init__(self, master):
        super().__init__(master)

        self.preferences = Preferences(self)
        self.preferences.grid(row=0, column=0, columnspan=3, padx=10, pady=10, sticky=tk.EW)

        self.output_directory = FrameOutputDirectory(self)
        self.output_directory.grid(row=1, column=0, columnspan=3, padx=10, pady=10, sticky=tk.EW)

        self.technical_attributes = TechnicalAttributes(self)
        self.technical_attributes.grid(row=2, column=0, columnspan=3, padx=10, pady=10, sticky=tk.EW)

        self.subprocess_output = SubprocessOutput(self)
        self.subprocess_output.grid(row=3, column=0, columnspan=3, padx=10, pady=10, sticky=tk.NSEW)

        self.start_button = ttk.Button(self, text="Beck-View-Digitize starten",
                                       style="beck-view-gui.TButton",
                                       command=self.start_digitization)
        self.start_button.grid(row=4, column=0, padx=10, pady=10, sticky=tk.EW)

        self.stop_button = ttk.Button(self, text="Beck-View-Digitize stoppen",
                                      style="beck-view-gui.TButton",
                                      command=self.stop_digitization,
                                      state="disabled")
        self.stop_button.grid(row=4, column=1, padx=10, pady=10, sticky=tk.EW)

        self.grid_rowconfigure(3, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        self.process: subprocess.Popen | None = None
        self.output_queue: queue.Queue = queue.Queue()

    # ------------------------------------------------------------------ helpers
    def log(self, text: str):
        self.subprocess_output.append(text)

    def is_running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def _set_running_state(self, running: bool):
        self.start_button.configure(state="disabled" if running else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")

    def refresh_theme_colors(self):
        """Wird von Application nach jedem Theme-Wechsel aufgerufen."""
        self.subprocess_output.refresh_colors()

    def collect_settings(self) -> dict:
        """Aktuelle Werte aller Eingabefelder (so wie sie in die Konfigurationsdatei gehören)."""
        settings: dict = {}
        for part in (self.preferences, self.output_directory, self.technical_attributes):
            settings.update(part.get_settings())
        return settings

    def apply_settings(self, settings: dict) -> None:
        for part in (self.preferences, self.output_directory, self.technical_attributes):
            part.apply_settings(settings)

    def build_command(self) -> list[str]:
        width, height = self.preferences.film_resolution.get().split(" x ")
        command = [
            str(DIGITIZE_PATH),
            f"--device={self.preferences.device_id.get()}",
            f"--width={width}",
            f"--height={height}",
            f"--max-count={self.preferences.frame_counter.get().split()[0]}",
            f"--output-path={self.output_directory.get()}",
            f"--chunk-size={self.technical_attributes.get()}",
            f"--camera-fps={self.preferences.camera_fps_value.get()}",
            f"--projector-fps={self.preferences.projector_fps_value.get()}",
            "--gui",
        ]
        if self.preferences.exposure_bracketing.get():
            command.append("--bracketing")
        if IS_WINDOWS and self.preferences.display_menu.get():
            command.append("--show-menu")
        return command

    # ------------------------------------------------------------------ start
    def start_digitization(self):
        if self.is_running():
            self.log("Beck-View-GUI - Beck-View-Digitize läuft bereits!\n")
            return

        self.log("Beck-View-GUI - Starte Digitalisierung...\n")

        if not DIGITIZE_PATH.exists():
            self.log(f"Beck-View-GUI - Programm nicht gefunden: {DIGITIZE_PATH}\n")
            return

        command = self.build_command()

        self.log(f"Beck-View-GUI - Beck-View-Digitize wird wie folgt gestartet: {' '.join(command)}\n")

        popen_kwargs: dict = dict(
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,  # stderr in denselben Strom, sonst Pipe-Stau
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        if IS_WINDOWS:
            popen_kwargs["creationflags"] = (subprocess.HIGH_PRIORITY_CLASS
                                             | subprocess.CREATE_NEW_PROCESS_GROUP
                                             | subprocess.CREATE_NO_WINDOW)
        else:
            popen_kwargs["start_new_session"] = True

        try:
            self.process = subprocess.Popen(command, **popen_kwargs)
        except OSError as e:
            self.log(f"Beck-View-GUI - Fehler beim Starten des Subprozesses: {e}\n")
            self.process = None
            return

        self.output_queue = queue.Queue()
        threading.Thread(target=self._reader_thread,
                         args=(self.process, self.output_queue),
                         daemon=True).start()

        self._set_running_state(True)
        self.after(50, self._poll_output)

    @staticmethod
    def _reader_thread(process: subprocess.Popen, out_queue: queue.Queue):
        """Läuft im Hintergrund: liest zeilenweise und meldet am Ende den Return-Code."""
        try:
            assert process.stdout is not None
            for line in process.stdout:
                out_queue.put(("line", line))
        finally:
            out_queue.put(("done", process.wait()))

    def _poll_output(self):
        """Läuft im GUI-Thread: leert die Queue und aktualisiert das Textfeld."""
        finished = False
        for _ in range(self.MAX_LINES_PER_TICK):
            try:
                kind, payload = self.output_queue.get_nowait()
            except queue.Empty:
                break
            if kind == "line":
                self.log(payload)
            else:
                self.log(f"Beck-View-GUI - Beck-View-Digitize wurde mit Return-Code "
                         f"'{payload}' beendet.\n")
                finished = True
                break

        if finished:
            self.process = None
            self._set_running_state(False)
        else:
            self.after(50, self._poll_output)

    # ------------------------------------------------------------------- stop
    def stop_digitization(self):
        if not self.is_running():
            self.log("Beck-View-GUI - Kein laufender Prozess 'Beck-View-Digitize' gefunden!\n")
            return

        self.log("Beck-View-GUI - Stoppe Beck-View-Digitize ...\n")
        self.terminate_process()

    def terminate_process(self):
        process = self.process
        if process is None or process.poll() is not None:
            return
        try:
            if IS_WINDOWS:
                process.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                process.terminate()
        except OSError as e:
            self.log(f"Beck-View-GUI - Fehler beim Stoppen von Beck-View-Digitize: {e}\n")
            return
        # Reagiert der Prozess nicht, nach 5 s hart beenden
        self.after(5000, self._force_kill, process)

    def _force_kill(self, process: subprocess.Popen):
        if process.poll() is None:
            self.log("Beck-View-GUI - Prozess reagiert nicht, wird beendet (kill).\n")
            try:
                process.kill()
            except OSError:
                pass


class Application(BaseWindow):
    def __init__(self):
        self.settings = load_settings()
        mode = self.settings.get("theme_mode", "auto")
        if mode not in THEME_MODES:
            mode = "auto"
        initial_theme = resolve_theme_name(mode)

        if ThemedTk is not None:
            # themebg=True: Fensterhintergrund passt zum gewählten Theme (wichtig bei dunklen Themes)
            super().__init__(theme=initial_theme, themebg=True)
        else:
            print("ttkthemes nicht installiert - verwende Standard-Theme "
                  "(Umschalten hell/dunkel nicht möglich).", file=sys.stderr)
            super().__init__()

        self.theme_mode = tk.StringVar(value=mode)
        self._applied_theme = initial_theme if ThemedTk is not None else None

        self.title("Beck View Digitalisierer")
        self.minsize(width=1280, height=800)
        self.geometry("1280x800")
        self.option_add("*tearOff", False)
        # größere Schrift in der Auswahlliste der Comboboxen
        self.option_add("*TCombobox*Listbox.font", BECK_VIEW_FONT)

        self._setup_styles()  # eigene Styles erst nach dem Theme setzen
        self._setup_icon()

        self.menu = MainMenu(self)
        self.config(menu=self.menu)

        self.layout = GroupLayout(self)
        self.layout.pack(fill="both", expand=True)
        # gespeicherte Werte überschreiben die Defaults aus dem Code
        self.layout.apply_settings(self.settings)
        self._restyle_comboboxes()

        self.protocol("WM_DELETE_WINDOW", self.on_closing)

        # Im Modus "Automatisch" regelmäßig das System abfragen
        self.after(THEME_POLL_MS, self._poll_system_theme)

    # ---------------------------------------------------------- configuration
    def save_configuration(self):
        """Menü Konfiguration -> schreibt die aktuellen Einstellungen nach ~/.beck-view-gui.json."""
        self.settings.update(self.layout.collect_settings())
        error = save_settings(self.settings)
        if error:
            self.layout.log(f"Beck-View-GUI - Einstellungen konnten nicht gespeichert werden: {error}\n")
            messagebox.showerror("Konfiguration speichern",
                                 f"{SETTINGS_FILE}\n\nkonnte nicht geschrieben werden:\n{error}",
                                 parent=self)
        else:
            self.layout.log(f"Beck-View-GUI - Einstellungen gespeichert in {SETTINGS_FILE}\n")

    def load_configuration(self):
        """Menü Konfiguration -> übernimmt die gespeicherten Werte erneut in die Eingabefelder."""
        if not (SETTINGS_FILE.is_file()):
            self.layout.log(f"Beck-View-GUI - Keine gespeicherten Einstellungen gefunden ({SETTINGS_FILE})\n")
            return
        self.layout.apply_settings(load_settings())
        self._restyle_comboboxes()
        self.layout.log(f"Beck-View-GUI - Einstellungen geladen aus {SETTINGS_FILE}\n")

    # ---------------------------------------------------------------- theming
    def on_theme_mode_changed(self):
        mode = self.theme_mode.get()
        self.settings["theme_mode"] = mode
        save_settings(self.settings)
        self._apply_theme(resolve_theme_name(mode))

    def _poll_system_theme(self):
        if self.theme_mode.get() == "auto":
            self._apply_theme(resolve_theme_name("auto"))
        self.after(THEME_POLL_MS, self._poll_system_theme)

    def _apply_theme(self, name: str):
        if ThemedTk is None or name == self._applied_theme:
            return
        try:
            self.set_theme(name)
        except tk.TclError as e:
            print(f"Theme '{name}' konnte nicht gesetzt werden: {e}", file=sys.stderr)
            return
        self._applied_theme = name
        self._setup_styles()  # Styles gelten pro Theme -> nach dem Wechsel neu setzen
        self.layout.refresh_theme_colors()
        self._restyle_comboboxes()

    def _restyle_comboboxes(self):
        """Die Aufklapplisten der Comboboxen sind klassische tk-Listboxen und folgen dem
        ttk-Theme nicht von selbst."""
        colors = themed_text_colors()
        for combo in self.layout.preferences.comboboxes():
            try:
                popdown = str(self.tk.call("ttk::combobox::PopdownWindow", combo))
                self.tk.call(f"{popdown}.f.l", "configure",
                             "-background", colors["background"],
                             "-foreground", colors["foreground"])
            except tk.TclError:
                pass

    @staticmethod
    def _setup_styles():
        style = ttk.Style()
        style.configure("beck-view-gui.TButton", font=BECK_VIEW_FONT)
        style.configure("beck-view-gui.TCheckbutton", font=BECK_VIEW_FONT)

    def _setup_icon(self):
        try:
            if sys.platform.startswith("win"):
                icon_file = find_asset("beck-view-gui.ico")
                if icon_file:
                    self.iconbitmap(str(icon_file))
            else:
                icon_file = find_asset("beck-view-logo.png")
                if icon_file:
                    self._icon = tk.PhotoImage(file=str(icon_file))
                    self.iconphoto(True, self._icon)
        except tk.TclError:
            pass  # Icon fehlt oder wird nicht unterstützt - nicht kritisch

    def on_closing(self):
        if self.layout.is_running():
            if not messagebox.askokcancel(
                    "Beenden",
                    "Beck-View-Digitize läuft noch.\nProzess stoppen und Programm beenden?",
                    parent=self):
                return
            self.layout.terminate_process()
        self.destroy()


if __name__ == "__main__":
    Application().mainloop()