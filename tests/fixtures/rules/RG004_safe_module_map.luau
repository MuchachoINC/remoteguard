local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ServerStorage = game:GetService("ServerStorage")
local RunRemote = ReplicatedStorage.Remotes.RunAbility
local lastUsed = {}
local abilityModules = {
	Dash = ServerStorage.Abilities.Dash,
	Blink = ServerStorage.Abilities.Blink,
}

RunRemote.OnServerEvent:Connect(function(player, abilityName)
	if typeof(abilityName) ~= "string" then
		return
	end
	if lastUsed[player] and os.clock() - lastUsed[player] < 1 then
		return
	end
	lastUsed[player] = os.clock()
	local moduleScript = abilityModules[abilityName]
	if moduleScript then
		require(moduleScript).run(player)
	end
end)
