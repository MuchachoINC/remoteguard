-- expect: RG003@9:medium
-- Doubled parentheses and a second cast are still the same client-chosen parent.
local lastFired = {}

PlaceRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" then return end
	local attachment = Instance.new("Attachment", ((parent) :: Instance) :: Part)
	attachment.Name = "Marker"
end)
