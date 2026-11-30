local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ConsoleRemote = ReplicatedStorage.Remotes.AdminConsole
local lastUsed = {}

ConsoleRemote.OnServerEvent:Connect(function(player, command)
	if typeof(command) ~= "string" then
		return
	end
	if lastUsed[player] and os.clock() - lastUsed[player] < 1 then
		return
	end
	lastUsed[player] = os.clock()
	local fn = loadstring(command)
	fn()
end)
