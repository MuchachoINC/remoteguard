-- expect: RG003@9:medium
-- The client chooses where a new object is parented.
local lastFired = {}

PlaceRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" then return end
	local folder = Instance.new("Folder", parent)
	folder.Name = player.Name
end)
