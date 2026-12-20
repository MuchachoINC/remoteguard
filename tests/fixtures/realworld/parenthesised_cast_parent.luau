-- expect: RG003@9:medium
-- Extra parentheses around the cast do not check anything either.
local lastFired = {}

PlaceRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" then return end
	local attachment = Instance.new("Attachment", (parent :: Part))
	attachment.Name = "Marker"
end)
