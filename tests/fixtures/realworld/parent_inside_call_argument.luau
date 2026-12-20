-- expect: RG001@9:low
-- The value goes to a helper whose result is the parent, so it is not the parent itself.
local lastFired = {}

PlaceRemote.OnServerEvent:Connect(function(player, key)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if lastFired[key] then return end
	local attachment = Instance.new("Attachment", (Slots.find(key)))
	attachment.Name = "Marker"
end)
