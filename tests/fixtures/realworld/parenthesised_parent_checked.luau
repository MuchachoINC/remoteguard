-- expect: none
-- The parent is class- and ownership-checked, so the parentheses change nothing.
local lastFired = {}

PlaceRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" then return end
	if not parent:IsA("BasePart") or not parent:IsDescendantOf(player.Character) then return end
	local attachment = Instance.new("Attachment", (parent :: Part))
	attachment.Name = "Marker"
end)
