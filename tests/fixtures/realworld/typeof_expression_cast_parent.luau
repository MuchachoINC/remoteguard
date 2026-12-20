-- expect: RG003@9:medium RG003@16:medium
-- `typeof(...)` holds an expression, so a comparison inside it is not a generic bracket.
local lastFired = {}

PlaceRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" then return end
	Instance.new("Attachment", parent :: typeof(1 > 0 and workspace.Part or workspace.OtherPart))
end)

MoveRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" then return end
	Instance.new("Attachment", (parent :: typeof(a < b)))
end)
