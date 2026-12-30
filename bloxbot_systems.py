"""Ready-made Roblox systems built from fixed templates (no AI, no network).

To add a system, add one ``System`` to ``SYSTEMS``. The window, the saving
rules and the tests work from that list.
"""
from dataclasses import dataclass

from bloxbot_changes import _project_root, _safe_target, create_script


@dataclass(frozen=True)
class SystemFile:
    path: str      # inside the project folder
    location: str  # where it goes in Roblox Studio
    source: str


@dataclass(frozen=True)
class System:
    name: str
    steps: str
    files: tuple


LEADERSTATS = '''-- Sistema de monedas (1 de 2): tabla de puntos.
-- En Studio: un Script dentro de ServerScriptService.
local Players = game:GetService("Players")

local function crearMarcador(player)
	local leaderstats = player:FindFirstChild("leaderstats")
	if not leaderstats then
		leaderstats = Instance.new("Folder")
		leaderstats.Name = "leaderstats"
		leaderstats.Parent = player
	end

	if not leaderstats:FindFirstChild("Monedas") then
		local monedas = Instance.new("IntValue")
		monedas.Name = "Monedas"
		monedas.Value = 0
		monedas.Parent = leaderstats
	end
end

Players.PlayerAdded:Connect(crearMarcador)
for _, player in Players:GetPlayers() do
	crearMarcador(player)
end
'''

COLLECT = '''-- Sistema de monedas (2 de 2): monedas que se recogen al tocarlas.
-- En Studio: un Script dentro de ServerScriptService.
-- Solo el servidor suma monedas. No hay RemoteEvent que un cliente pueda usar.
local CollectionService = game:GetService("CollectionService")
local Players = game:GetService("Players")

local ETIQUETA = "Moneda" -- etiqueta (Tag) de cada pieza que da monedas
local VALOR = 1
local SEGUNDOS_PARA_VOLVER = 5

local preparadas = {}

local function preparar(moneda)
	if not moneda:IsA("BasePart") or preparadas[moneda] then
		return
	end
	preparadas[moneda] = true
	local disponible = true
	local transparencia = moneda.Transparency

	moneda.Touched:Connect(function(parte)
		if not disponible or not CollectionService:HasTag(moneda, ETIQUETA) then
			return
		end
		local personaje = parte.Parent
		local player = personaje and Players:GetPlayerFromCharacter(personaje)
		local humanoid = personaje and personaje:FindFirstChildOfClass("Humanoid")
		if not player or not humanoid or humanoid.Health <= 0 then
			return
		end
		local leaderstats = player:FindFirstChild("leaderstats")
		local monedas = leaderstats and leaderstats:FindFirstChild("Monedas")
		if not monedas then
			return
		end

		disponible = false
		monedas.Value += VALOR
		moneda.Transparency = 1
		task.delay(SEGUNDOS_PARA_VOLVER, function()
			moneda.Transparency = transparencia
			disponible = true
		end)
	end)
end

CollectionService:GetInstanceAddedSignal(ETIQUETA):Connect(preparar)
for _, moneda in CollectionService:GetTagged(ETIQUETA) do
	preparar(moneda)
end
'''

SYSTEMS = (
    System(
        name="Monedas con tabla de puntos",
        steps=(
            "BloxBot no mete los scripts en Studio: cópialos tú.\n"
            "1. En Studio, en ServerScriptService, crea un Script por cada archivo y pega su código.\n"
            "2. En Workspace, crea una Part, márcala Anchored y añádele la etiqueta (Tag) Moneda.\n"
            "3. Pulsa Play y toca la pieza. Tu contador sube 1; la moneda vuelve en 5 segundos.\n"
            "Las monedas NO se guardan al salir del juego."
        ),
        files=(
            SystemFile("ServerScriptService/MonedasMarcador.server.lua",
                       "ServerScriptService → Script llamado MonedasMarcador", LEADERSTATS),
            SystemFile("ServerScriptService/MonedasRecogibles.server.lua",
                       "ServerScriptService → Script llamado MonedasRecogibles", COLLECT),
        ),
    ),
)


def save_system(root, system, approved=False):
    """Create every file of a system, or none. Existing files are never touched."""
    if approved is not True:
        raise PermissionError("Explicit approval is required before creating scripts.")
    root = _project_root(root)
    targets = [_safe_target(root, item.path)[0] for item in system.files]
    taken = [item.path for item, target in zip(system.files, targets) if target.exists()]
    if taken:
        raise FileExistsError(
            "No se guardó nada porque ya existe: " + ", ".join(taken) + ". BloxBot no sobrescribe."
        )

    files, folders = [], []
    try:
        for item, target in zip(system.files, targets):
            missing = [p for p in target.parents if p != root and root in p.parents and not p.exists()]
            for folder in reversed(missing):
                folder.mkdir()
                folders.append(folder)
            create_script(root, item.path, item.source, approved=True)
            files.append(target)
    except Exception:
        for target in files:
            target.unlink(missing_ok=True)
        for folder in reversed(folders):
            try:
                folder.rmdir()
            except OSError:
                pass  # not empty: something else put a file there
        raise
    return [item.path for item in system.files]
