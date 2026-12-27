-- BloxBot Studio bridge: connection-only prototype.
-- Sends a heartbeat and basic experience IDs; never reads or edits place contents.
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
local connected = false
local failureLogged = false
local generation = 0
local HEARTBEAT_SECONDS = 15
local RETRY_START_SECONDS = 5
local RETRY_MAX_SECONDS = 30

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

    local success = ok and response ~= nil and response.Success == true
    if success then
        if not connected then
            print("[BloxBot] Connected to local companion.")
        end
        connected = true
        failureLogged = false
        return true
    end

    if not running then
        return false
    end
    if connected then
        warn("[BloxBot] Connection lost. Retrying automatically...")
    elseif not failureLogged then
        if not ok then
            warn("[BloxBot] Cannot reach local companion. Check that app.py is running and localhost permission is allowed.")
        elseif response then
            warn("[BloxBot] Local companion returned HTTP " .. tostring(response.StatusCode) .. ". Retrying...")
        end
    end
    connected = false
    failureLogged = true
    return false
end

local function stop()
    running = false
    connected = false
    failureLogged = false
    generation += 1
    button:SetActive(false)
    print("[BloxBot] Disconnected.")
end

button.Click:Connect(function()
    if running then
        stop()
        return
    end

    running = true
    generation += 1
    local myGeneration = generation
    local retryDelay = RETRY_START_SECONDS
    button:SetActive(true)
    print("[BloxBot] Connecting to http://127.0.0.1:8765 ...")

    task.spawn(function()
        while running and generation == myGeneration do
            local success = sendHeartbeat()
            if success then
                retryDelay = RETRY_START_SECONDS
                task.wait(HEARTBEAT_SECONDS)
            else
                task.wait(retryDelay)
                retryDelay = math.min(retryDelay * 2, RETRY_MAX_SECONDS)
            end
        end
    end)
end)

plugin.Unloading:Connect(stop)
