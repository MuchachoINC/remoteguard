-- expect: RG003@9:medium RG003@17:medium RG003@24:medium
-- `parent or workspace` still lets the client pick the parent whenever it sends one.
local lastFired = {}

PlaceRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" then return end
	local attachment = Instance.new("Attachment", parent or workspace)
	attachment.Name = "Marker"
end)

CastRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" then return end
	Instance.new("Attachment", (parent :: Instance) or workspace:FindFirstChild("Props"))
end)

GroupedRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" then return end
	Instance.new("Attachment", (parent or workspace))
end)
