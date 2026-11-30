local ReplicatedStorage = game:GetService("ReplicatedStorage")
local SpawnRemote = ReplicatedStorage.Remotes.SpawnObject
local cooldown = {}

SpawnRemote.OnServerEvent:Connect(function(player, className)
	assert(type(className) == "string")
	if cooldown[player] and os.clock() - cooldown[player] < 1 then
		return
	end
	cooldown[player] = os.clock()
	local obj = Instance.new(className)
	obj.Parent = workspace
end)
