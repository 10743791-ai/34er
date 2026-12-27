-- BloxBot Studio bridge.
-- Local-only, read-only project inspection. This plugin never edits or executes place scripts.
local HttpService = game:GetService("HttpService")
local ScriptEditorService = game:GetService("ScriptEditorService")

local toolbar = plugin:CreateToolbar("BloxBot")
local openButton = toolbar:CreateButton(
    "BloxBotPanel",
    "Open the BloxBot connection and read-only scan panel",
    "rbxassetid://4458901886",
    "BloxBot"
)
openButton.ClickableWhenViewportHidden = true

local widgetInfo = DockWidgetPluginGuiInfo.new(
    Enum.InitialDockState.Right,
    false,
    false,
    340,
    360,
    280,
    320
)
local widget = plugin:CreateDockWidgetPluginGuiAsync("BloxBotStudioPanel_v1", widgetInfo)
widget.Title = "BloxBot"

local frame = Instance.new("Frame")
frame.Name = "Main"
frame.Size = UDim2.fromScale(1, 1)
frame.BackgroundColor3 = Color3.fromRGB(36, 39, 46)
frame.BorderSizePixel = 0
frame.Parent = widget

local padding = Instance.new("UIPadding")
padding.PaddingTop = UDim.new(0, 12)
padding.PaddingBottom = UDim.new(0, 12)
padding.PaddingLeft = UDim.new(0, 12)
padding.PaddingRight = UDim.new(0, 12)
padding.Parent = frame

local layout = Instance.new("UIListLayout")
layout.Padding = UDim.new(0, 8)
layout.SortOrder = Enum.SortOrder.LayoutOrder
layout.Parent = frame

local function makeLabel(text, height, order)
    local label = Instance.new("TextLabel")
    label.BackgroundTransparency = 1
    label.Size = UDim2.new(1, 0, 0, height)
    label.Font = Enum.Font.SourceSans
    label.TextSize = 16
    label.TextColor3 = Color3.fromRGB(235, 238, 242)
    label.TextXAlignment = Enum.TextXAlignment.Left
    label.TextYAlignment = Enum.TextYAlignment.Center
    label.TextWrapped = true
    label.Text = text
    label.LayoutOrder = order
    label.Parent = frame
    return label
end

local function makeButton(text, height, order)
    local button = Instance.new("TextButton")
    button.Size = UDim2.new(1, 0, 0, height)
    button.BackgroundColor3 = Color3.fromRGB(63, 105, 164)
    button.BorderSizePixel = 0
    button.Font = Enum.Font.SourceSansBold
    button.TextSize = 17
    button.TextColor3 = Color3.new(1, 1, 1)
    button.Text = text
    button.LayoutOrder = order
    button.Parent = frame
    return button
end

local connectionLabel = makeLabel("Connection: disconnected", 42, 1)
local connectionButton = makeButton("Connect to BloxBot", 36, 2)
local privacyLabel = makeLabel(
    "Read-only scan: Explorer names, paths, classes, and script source are sent only to the BloxBot service on this PC (127.0.0.1). Raw script text is discarded after local analysis.",
    80,
    3
)
privacyLabel.TextSize = 14
local scanButton = makeButton("Scan Explorer + scripts", 40, 4)
local scanLabel = makeLabel("No scan has been run in this Studio session.", 52, 5)
scanLabel.TextColor3 = Color3.fromRGB(198, 211, 227)

local BASE_URL = "http://127.0.0.1:8765"
local HEARTBEAT_URL = BASE_URL .. "/heartbeat"
local SCAN_START_URL = BASE_URL .. "/studio/scan/start"
local SCAN_CHUNK_URL = BASE_URL .. "/studio/scan/chunk"
local SCAN_COMPLETE_URL = BASE_URL .. "/studio/scan/complete"
local SCAN_CANCEL_URL = BASE_URL .. "/studio/scan/cancel"

local HEARTBEAT_SECONDS = 15
local RETRY_START_SECONDS = 5
local RETRY_MAX_SECONDS = 30
local MAX_INSTANCES = 1500
local MAX_SCRIPTS = 500
local MAX_SCRIPT_SOURCE_BYTES = 20000
local MAX_TOTAL_SOURCE_BYTES = 2000000
local MAX_CHUNK_BODY_BYTES = 48 * 1024
local MAX_CHUNK_ITEMS = 80

-- Limit traversal to user project services rather than Studio internals.
local SCAN_SERVICES = {
    "Workspace", "Players", "Lighting", "MaterialService", "ReplicatedFirst",
    "ReplicatedStorage", "ServerScriptService", "ServerStorage", "StarterGui",
    "StarterPack", "StarterPlayer", "Teams", "SoundService", "TextChatService",
}

local running = false
local connected = false
local failureLogged = false
local connectionGeneration = 0
local scanBusy = false
local scanCancellationRequested = false

local function setConnectionText(text)
    connectionLabel.Text = text
end

local function setScanText(text)
    scanLabel.Text = text
end

local function requestJson(url, payload)
    local ok, response = pcall(function()
        return HttpService:RequestAsync({
            Url = url,
            Method = "POST",
            Headers = { ["Content-Type"] = "application/json" },
            Body = HttpService:JSONEncode(payload),
        })
    end)

    if not ok then
        return nil, tostring(response)
    end
    if not response or response.Success ~= true then
        local statusCode = response and response.StatusCode or "unknown"
        local responseBody = response and response.Body or ""
        return nil, "HTTP " .. tostring(statusCode) .. ": " .. string.sub(responseBody, 1, 180)
    end

    local decodedOk, data = pcall(function()
        return HttpService:JSONDecode(response.Body)
    end)
    if not decodedOk or type(data) ~= "table" then
        return nil, "The local service returned invalid JSON."
    end
    return data, nil
end

local function sendHeartbeat(expectedGeneration)
    local data, requestError = requestJson(HEARTBEAT_URL, {
        studio_version = "BloxBot Studio Bridge v2",
        place_id = game.PlaceId,
        game_id = game.GameId,
        place_version = game.PlaceVersion,
    })

    -- A request may finish after the user pressed Disconnect. Ignore stale replies.
    if not running or connectionGeneration ~= expectedGeneration then
        return nil
    end

    if data and data.ok == true then
        if not connected then
            print("[BloxBot] Connected to local companion.")
        end
        connected = true
        failureLogged = false
        setConnectionText("Connection: connected to BloxBot on this PC")
        connectionButton.Text = "Disconnect"
        return true
    end

    if connected then
        warn("[BloxBot] Connection lost. Retrying automatically...")
    elseif not failureLogged then
        warn("[BloxBot] Local companion unavailable: " .. tostring(requestError))
    end
    connected = false
    failureLogged = true
    setConnectionText("Connection: offline — start BloxBot on this PC")
    connectionButton.Text = "Disconnect (retrying)"
    return false
end

local function stopConnection()
    running = false
    if scanBusy then
        scanCancellationRequested = true
    end
    connected = false
    failureLogged = false
    connectionGeneration += 1
    connectionButton.Text = "Connect to BloxBot"
    setConnectionText("Connection: disconnected")
end

local function startConnection()
    if running then
        return
    end

    running = true
    connectionGeneration += 1
    local myGeneration = connectionGeneration
    local retryDelay = RETRY_START_SECONDS
    connectionButton.Text = "Disconnect"
    setConnectionText("Connection: connecting to 127.0.0.1:8765…")

    task.spawn(function()
        while running and connectionGeneration == myGeneration do
            local success = sendHeartbeat(myGeneration)
            if success == nil then
                break
            elseif success then
                retryDelay = RETRY_START_SECONDS
                task.wait(HEARTBEAT_SECONDS)
            else
                task.wait(retryDelay)
                retryDelay = math.min(retryDelay * 2, RETRY_MAX_SECONDS)
            end
        end
    end)
end

connectionButton.Activated:Connect(function()
    if running then
        stopConnection()
    else
        startConnection()
    end
end)

local function getDepth(instance)
    local depth = 0
    local current = instance
    while current and current ~= game and depth < 128 do
        depth += 1
        current = current.Parent
    end
    return depth
end

local function getProjectDescendants()
    local result = {}
    for _, serviceName in ipairs(SCAN_SERVICES) do
        local ok, service = pcall(function()
            return game:GetService(serviceName)
        end)
        if ok and service then
            table.insert(result, service)
            for _, instance in ipairs(service:GetDescendants()) do
                table.insert(result, instance)
            end
        end
    end
    return result
end

local function cancelScan(scanId, token)
    if not scanId or not token then
        return
    end
    requestJson(SCAN_CANCEL_URL, {
        scan_id = scanId,
        token = token,
    })
end

local function runReadOnlyScan()
    if scanBusy then
        return
    end
    if not running or not connected then
        setScanText("Connect to BloxBot before starting a scan.")
        return
    end

    scanBusy = true
    scanCancellationRequested = false
    local scanConnectionGeneration = connectionGeneration
    scanButton.Active = false
    scanButton.AutoButtonColor = false
    setScanText("Reading the Explorer tree. No project changes will be made…")

    local scanId = nil
    local token = nil
    local success, scanError = pcall(function()
        local function assertScanActive()
            if scanCancellationRequested or not running or not connected
                or connectionGeneration ~= scanConnectionGeneration then
                error("Scan cancelled because the BloxBot connection was stopped or lost.", 0)
            end
        end

        assertScanActive()
        local descendants = getProjectDescendants()
        if #descendants > MAX_INSTANCES then
            error("This place has " .. tostring(#descendants)
                .. " descendants. The safe scan limit is " .. tostring(MAX_INSTANCES)
                .. "; no data was uploaded.")
        end

        local scriptCount = 0
        for _, instance in ipairs(descendants) do
            if instance:IsA("LuaSourceContainer") then
                scriptCount += 1
            end
        end
        if scriptCount > MAX_SCRIPTS then
            error("This place has " .. tostring(scriptCount)
                .. " scripts. The safe scan limit is " .. tostring(MAX_SCRIPTS)
                .. "; no data was uploaded.")
        end

        local started, startError = requestJson(SCAN_START_URL, {
            studio_version = "BloxBot Studio Bridge v2",
            place_id = game.PlaceId,
            game_id = game.GameId,
            place_version = game.PlaceVersion,
        })
        if not started then
            error("Could not start scan: " .. tostring(startError))
        end
        scanId = started.scan_id
        token = started.token
        if type(scanId) ~= "string" or type(token) ~= "string" then
            error("The local service did not create a valid scan session.")
        end

        local chunkItems = {}
        local sequence = 0
        local instanceCount = 0
        local sourceBytes = 0
        local analysedSourceCount = 0

        local function encodeChunk(items)
            return HttpService:JSONEncode({
                scan_id = scanId,
                token = token,
                sequence = sequence,
                items = items,
            })
        end

        local function sendChunk()
            assertScanActive()
            if #chunkItems == 0 then
                return
            end
            local response, chunkError = requestJson(SCAN_CHUNK_URL, {
                scan_id = scanId,
                token = token,
                sequence = sequence,
                items = chunkItems,
            })
            if not response then
                error("Could not upload scan chunk " .. tostring(sequence) .. ": "
                    .. tostring(chunkError))
            end
            sequence += 1
            chunkItems = {}
        end

        local function addItem(item)
            table.insert(chunkItems, item)
            if #chunkItems > MAX_CHUNK_ITEMS or #encodeChunk(chunkItems) > MAX_CHUNK_BODY_BYTES then
                table.remove(chunkItems)
                if #chunkItems == 0 then
                    error("One Explorer item is too large for the safe upload limit.")
                end
                sendChunk()
                table.insert(chunkItems, item)
                if #encodeChunk(chunkItems) > MAX_CHUNK_BODY_BYTES then
                    table.remove(chunkItems)
                    error("One Explorer item is too large for the safe upload limit.")
                end
            end
        end

        for index, instance in ipairs(descendants) do
            assertScanActive()
            local pathOk, fullName = pcall(function()
                return instance:GetFullName()
            end)
            local path = pathOk and tostring(fullName) or ("[path unavailable #" .. tostring(index) .. "]")
            path = string.sub(path, 1, 512)

            local instanceName = string.sub(tostring(instance.Name), 1, 200)
            local className = string.sub(tostring(instance.ClassName), 1, 100)
            addItem({
                kind = "instance",
                path = path,
                name = instanceName,
                class_name = className,
                depth = getDepth(instance),
            })
            instanceCount += 1

            if instance:IsA("LuaSourceContainer") then
                local scriptItem = {
                    kind = "script",
                    path = path,
                    class_name = className,
                }
                local sourceOk, source = pcall(function()
                    return ScriptEditorService:GetEditorSource(instance)
                end)

                if not sourceOk or type(source) ~= "string" then
                    scriptItem.skip_reason = "source_unavailable"
                elseif #source > MAX_SCRIPT_SOURCE_BYTES then
                    scriptItem.skip_reason = "script_too_large"
                elseif sourceBytes + #source > MAX_TOTAL_SOURCE_BYTES then
                    scriptItem.skip_reason = "scan_source_limit"
                else
                    scriptItem.source = source
                    sourceBytes += #source
                    analysedSourceCount += 1
                end
                addItem(scriptItem)
            end

            if index % 100 == 0 then
                setScanText("Preparing scan… " .. tostring(index) .. " / " .. tostring(#descendants)
                    .. " Explorer objects")
                task.wait()
            end
        end

        sendChunk()
        assertScanActive()
        setScanText("Analysing " .. tostring(analysedSourceCount) .. " script(s) locally…")

        assertScanActive()
        local completed, completeError = requestJson(SCAN_COMPLETE_URL, {
            scan_id = scanId,
            token = token,
        })
        if not completed then
            error("Could not finish scan: " .. tostring(completeError))
        end
        assertScanActive()

        local summary = completed.summary or {}
        setScanText(
            "Scan complete: " .. tostring(summary.instance_count or instanceCount)
            .. " objects, " .. tostring(summary.script_count or scriptCount)
            .. " scripts, " .. tostring(summary.warning_count or 0)
            .. " warnings, " .. tostring(summary.info_count or 0)
            .. " review hints. Use BloxBot on Windows to view the report."
        )
        print("[BloxBot] Read-only Explorer and script scan completed.")
    end)

    if not success then
        cancelScan(scanId, token)
        setScanText("Scan failed: " .. tostring(scanError))
        warn("[BloxBot] Read-only scan failed: " .. tostring(scanError))
    end

    scanBusy = false
    scanButton.Active = true
    scanButton.AutoButtonColor = true
end

scanButton.Activated:Connect(function()
    task.spawn(runReadOnlyScan)
end)

openButton.Click:Connect(function()
    widget.Enabled = not widget.Enabled
end)

plugin.Unloading:Connect(function()
    stopConnection()
end)
