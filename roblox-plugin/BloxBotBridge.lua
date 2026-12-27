-- BloxBot Studio bridge: connection-only prototype.
-- This plugin sends a heartbeat; it does not inspect or edit place scripts.
local HttpService = game:GetService("HttpService")
local toolbar = plugin:CreateToolbar("BloxBot")
local button = toolbar:CreateButton(
    "BloxBotStatus",
    "Connect or disconnect from the local BloxBot companion",
    "rbxassetid://4458901886",
    "BloxBot"
)
button.ClickableWhenViewportHidden = true

local URL = "http://127.0.0.1:8765/heartbeat"
local running = false
local generation = 0
local INTERVAL_SECONDS = 15

local function sendHeartbeat()
    local ok, response = pcall(function()
        return HttpService:RequestAsync({
            Url = URL,
            Method = "POST",
            Headers = { ["Content-Type"] = "application/json" },
            Body = HttpService:JSONEncode({
                studio_version = "Roblox Studio plugin",
                place_id = game.PlaceId,
                game_id = game.GameId,
                place_version = game.PlaceVersion
            })
        })
    end)
    if ok and response.Success then
        button:SetActive(true)
        return true
    end
    button:SetActive(false)
    warn("[BloxBot] Local companion unavailable. Start app.py and approve the plugin's localhost request if prompted.")
    return false
end

local function stop()
    running = false
    generation += 1
    button:SetActive(false)
end

button.Click:Connect(function()
    if running then
        stop()
        print("[BloxBot] Disconnected.")
        return
    end
    running = true
    generation += 1
    local myGeneration = generation
    print("[BloxBot] Connecting to local companion...")
    task.spawn(function()
        while running and generation == myGeneration do
            sendHeartbeat()
            task.wait(INTERVAL_SECONDS)
        end
    end)
end)

plugin.Unloading:Connect(stop)
