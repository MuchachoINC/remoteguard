-- expect: RG003@10:medium RG003@18:medium RG003@25:medium
-- A comma inside a generic type does not end the cast.
type Both<T, U> = T & U
local lastFired = {}

PlaceRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" then return end
	local attachment = Instance.new("Attachment", (parent :: Both<Instance, Map<string, Part>>))
	attachment.Name = "Marker"
end)

MoveRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" then return end
	Instance.new("Attachment", parent :: Both<<T>(T) -> T, Instance>)
end)

SpinRemote.OnServerEvent:Connect(function(player, parent)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(parent) ~= "Instance" then return end
	Instance.new("Attachment", parent :: Instance | () -> ...<T>(T) -> T)
end)
