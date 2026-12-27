-- BloxBot Studio bridge.
-- Local-only, read-only project inspection. This plugin never edits or executes place scripts.
local HttpService = game:GetService("HttpService")
local ScriptEditorService = game:GetService("ScriptEditorService")

local toolbar = plugin:CreateToolbar("BloxBot")
local openButton = toolbar:CreateButton(
    "BloxBotPanel",
    "Abre el panel de conexión y análisis de solo lectura de BloxBot",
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

local connectionLabel = makeLabel("Conexión: desconectada", 42, 1)
local connectionButton = makeButton("Conectar a BloxBot", 36, 2)
local privacyLabel = makeLabel(
    "Análisis de solo lectura: los nombres, rutas, clases y código fuente se envían solo al servicio local de BloxBot (127.0.0.1). El código se descarta tras el análisis.",
    80,
    3
)
privacyLabel.TextSize = 14
local scanButton = makeButton("Analizar Explorer y scripts", 40, 4)
local scanLabel = makeLabel("Aún no se ha analizado esta sesión de Studio.", 52, 5)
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
local MAX_SCRIPT_SOURCE_BYTES = 32000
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
        return nil, "El servicio local devolvió JSON no válido."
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
            print("[BloxBot] Conectado al servicio local.")
        end
        connected = true
        failureLogged = false
        setConnectionText("Conexión: conectado a BloxBot en este equipo")
        connectionButton.Text = "Desconectar"
        return true
    end

    if connected then
        warn("[BloxBot] Se perdió la conexión. Reintentando automáticamente…")
    elseif not failureLogged then
        warn("[BloxBot] Servicio local no disponible: " .. tostring(requestError))
    end
    connected = false
    failureLogged = true
    setConnectionText("Conexión: sin conexión — inicia BloxBot en este equipo")
    connectionButton.Text = "Desconectar (reintentando)"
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
    connectionButton.Text = "Conectar a BloxBot"
    setConnectionText("Conexión: desconectada")
end

local function startConnection()
    if running then
        return
    end

    running = true
    connectionGeneration += 1
    local myGeneration = connectionGeneration
    local retryDelay = RETRY_START_SECONDS
    connectionButton.Text = "Desconectar"
    setConnectionText("Conectando a 127.0.0.1:8765…")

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
        setScanText("Conecta BloxBot antes de iniciar el análisis.")
        return
    end

    scanBusy = true
    scanCancellationRequested = false
    local scanConnectionGeneration = connectionGeneration
    scanButton.Active = false
    scanButton.AutoButtonColor = false
    setScanText("Leyendo el árbol del Explorer. No se cambiará el proyecto…")

    local scanId = nil
    local token = nil
    local success, scanError = pcall(function()
        local function assertScanActive()
            if scanCancellationRequested or not running or not connected
                or connectionGeneration ~= scanConnectionGeneration then
                error("Análisis cancelado: la conexión de BloxBot se detuvo o se perdió.", 0)
            end
        end

        assertScanActive()
        local descendants = getProjectDescendants()
        local scriptCount = 0
        for _, instance in ipairs(descendants) do
            if instance:IsA("LuaSourceContainer") then
                scriptCount += 1
            end
        end
        if scriptCount > MAX_SCRIPTS then
            error("El proyecto tiene " .. tostring(scriptCount)
            .. " scripts. El límite seguro es " .. tostring(MAX_SCRIPTS)
            .. "; no se envió ningún dato.")
        end

        -- Keep every script in the report; omit excess non-script Explorer objects.
        local otherBudget = MAX_INSTANCES - scriptCount
        local omittedCount = math.max(0, #descendants - scriptCount - otherBudget)

        local started, startError = requestJson(SCAN_START_URL, {
            studio_version = "BloxBot Studio Bridge v2",
            place_id = game.PlaceId,
            game_id = game.GameId,
            place_version = game.PlaceVersion,
            omitted_instance_count = omittedCount,
        })
        if not started then
            error("No se pudo iniciar el análisis: " .. tostring(startError))
        end
        scanId = started.scan_id
        token = started.token
        if type(scanId) ~= "string" or type(token) ~= "string" then
            error("El servicio local no creó una sesión de análisis válida.")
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
                error("No se pudo enviar el bloque " .. tostring(sequence) .. ": "
                    .. tostring(chunkError))
            end
            sequence += 1
            chunkItems = {}
        end

        local function addItem(item)
            if item.source and #encodeChunk({item}) > MAX_CHUNK_BODY_BYTES then
                sourceBytes -= #item.source
                item.source = nil
                item.skip_reason = "script_too_large"
                analysedSourceCount -= 1
            end
            table.insert(chunkItems, item)
            if #chunkItems > MAX_CHUNK_ITEMS or #encodeChunk(chunkItems) > MAX_CHUNK_BODY_BYTES then
                table.remove(chunkItems)
                if #chunkItems == 0 then
                    error("Un elemento del Explorer supera el límite seguro de envío.")
                end
                sendChunk()
                table.insert(chunkItems, item)
                if #encodeChunk(chunkItems) > MAX_CHUNK_BODY_BYTES then
                    table.remove(chunkItems)
                    error("Un elemento del Explorer supera el límite seguro de envío.")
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
            local isScript = instance:IsA("LuaSourceContainer")
            if isScript or otherBudget > 0 then
                if not isScript then
                    otherBudget -= 1
                end
                addItem({
                    kind = "instance",
                    path = path,
                    name = instanceName,
                    class_name = className,
                    depth = getDepth(instance),
                })
                instanceCount += 1
            end

            if isScript then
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
                setScanText("Preparando análisis… " .. tostring(index) .. " / " .. tostring(#descendants)
                    .. " objetos del Explorer")
                task.wait()
            end
        end

        sendChunk()
        assertScanActive()
        setScanText("Analizando " .. tostring(analysedSourceCount) .. " script(s) en este equipo…")

        assertScanActive()
        local completed, completeError = requestJson(SCAN_COMPLETE_URL, {
            scan_id = scanId,
            token = token,
        })
        if not completed then
            error("No se pudo completar el análisis: " .. tostring(completeError))
        end
        assertScanActive()

        local summary = completed.summary or {}
        setScanText(
            "Análisis completo: " .. tostring(summary.instance_count or instanceCount)
            .. " objetos, " .. tostring(summary.script_count or scriptCount)
            .. " scripts, " .. tostring(summary.warning_count or 0)
            .. " advertencias, " .. tostring(summary.info_count or 0)
            .. " avisos de revisión. "
            .. (omittedCount > 0 and (tostring(omittedCount) .. " objetos no relacionados con scripts se omitieron. ") or "")
            .. "Abre BloxBot en Windows para ver el informe."
        )
        print("[BloxBot] Análisis de solo lectura completado.")
    end)

    if not success then
        cancelScan(scanId, token)
        setScanText("Falló el análisis: " .. tostring(scanError))
        warn("[BloxBot] Falló el análisis de solo lectura: " .. tostring(scanError))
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
