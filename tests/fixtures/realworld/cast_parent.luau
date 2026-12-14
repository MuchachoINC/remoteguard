-- expect: RG003@9:medium
-- A type cast on the client-chosen parent does not check anything at runtime.
local lastFired = {}

PlaceRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" then return end
	local attachment = Instance.new("Attachment", parent :: Instance)
	attachment.Name = "Marker"
end)
