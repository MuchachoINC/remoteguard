-- expect: none
-- The fallback parent is fine once the client's choice is checked, or when it comes last.
local lastFired = {}
local props = {}

PlaceRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" or not parent:IsA("BasePart") then return end
	if not props[player] or not parent:IsDescendantOf(props[player]) then return end
	Instance.new("Attachment", parent or workspace)
end)

LastRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" then return end
	Instance.new("Attachment", workspace or parent)
end)
