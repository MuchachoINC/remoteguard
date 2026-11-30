local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ServerStorage = game:GetService("ServerStorage")
local RunRemote = ReplicatedStorage.Remotes.RunAbility
local lastUsed = {}

RunRemote.OnServerEvent:Connect(function(player, moduleName)
	if typeof(moduleName) ~= "string" then
		return
	end
	if lastUsed[player] and os.clock() - lastUsed[player] < 1 then
		return
	end
	lastUsed[player] = os.clock()
	local ability = require(ServerStorage.Abilities:FindFirstChild(moduleName))
	ability.run(player)
end)
