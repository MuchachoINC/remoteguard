local ReplicatedStorage = game:GetService("ReplicatedStorage")
local AttackRemote = ReplicatedStorage.Remotes.Attack
local cooldown = {}

AttackRemote.OnServerEvent:Connect(function(player, target)
	if cooldown[player] and tick() - cooldown[player] < 0.8 then
		return
	end
	cooldown[player] = tick()
	local humanoid = target.Humanoid
	humanoid:TakeDamage(10)
end)
