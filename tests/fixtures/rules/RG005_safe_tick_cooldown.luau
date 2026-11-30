local ReplicatedStorage = game:GetService("ReplicatedStorage")
local JumpRemote = ReplicatedStorage.Remotes.SuperJump
local lastJump = {}

JumpRemote.OnServerEvent:Connect(function(player, charge)
	if typeof(charge) ~= "number" then
		return
	end
	if lastJump[player] and tick() - lastJump[player] < 3 then
		return
	end
	lastJump[player] = tick()
	print(player.Name, "jumped")
end)
