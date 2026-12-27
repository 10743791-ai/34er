-- BloxBot Studio bridge (connection-only prototype).
-- Install as a local Studio plugin. It does not read or modify game scripts.
local HttpService = game:GetService("HttpService")
local toolbar = plugin:CreateToolbar("BloxBot")
local button = toolbar:CreateButton(
    "BloxBotStatus",
    "Send a connection heartbeat to the local BloxBot companion",
    "rbxassetid://4458901886",
    "BloxBot"
)

local URL = "http://127.0.0.1:8765/heartbeat"
local running = false

local function sendHeartbeat()
    local ok, response = pcall(function()
        return HttpService:RequestAsync({
            Url = URL,
            Method = "POST",
            Headers = { ["Content-Type"] = "application/json" },
            Body = HttpService:JSONEncode({ studio_version = "Roblox Studio plugin" })
        })
    end)
    if ok and response.Success then
        button:SetActive(true)
        return true
    end
    button:SetActive(false)
    warn("[BloxBot] Could not reach local companion. Check that app.py is running and Studio HTTP requests are permitted.")
    return false
end

button.Click:Connect(function()
    if running then
        running = false
        button:SetActive(false)
        return
    end
    running = true
    sendHeartbeat()
    task.spawn(function()
        while running do
            task.wait(10)
            if running then sendHeartbeat() end
        end
    end)
end)

plugin.Unloading:Connect(function()
    running = false
end)
