local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ServerScriptService = game:GetService("ServerScriptService")
local Plots = require(ServerScriptService.Modules.Plots)
local DeleteRemote = ReplicatedStorage.Remotes.DeleteBuild
local lastUsed = {}

DeleteRemote.OnServerEvent:Connect(function(player, part)
	if not Plots.isOwnedBy(player, part) then
		return
	end
	if lastUsed[player] and os.clock() - lastUsed[player] < 1 then
		return
	end
	lastUsed[player] = os.clock()
	part:Destroy()
end)
