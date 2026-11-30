local ReplicatedStorage = game:GetService("ReplicatedStorage")
local MarkRemote = ReplicatedStorage.Remotes.PlaceMarker
local cooldown = {}

MarkRemote.OnServerEvent:Connect(function(player, position)
	if typeof(position) ~= "Vector3" then
		return
	end
	if cooldown[player] and os.clock() - cooldown[player] < 1 then
		return
	end
	cooldown[player] = os.clock()
	local marker = Instance.new("Part")
	marker.Anchored = true
	marker.Position = position
	marker.Parent = workspace
end)
