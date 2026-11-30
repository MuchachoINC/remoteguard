local ReplicatedStorage = game:GetService("ReplicatedStorage")
local HealRemote = ReplicatedStorage.Remotes.UseMedkit
local cooldown = {}

HealRemote.OnServerEvent:Connect(function(player, character)
	if character ~= player.Character then
		return
	end
	if cooldown[player] and os.clock() - cooldown[player] < 5 then
		return
	end
	cooldown[player] = os.clock()
	local humanoid = character:FindFirstChildOfClass("Humanoid")
	if humanoid then
		humanoid.Health = humanoid.MaxHealth
	end
end)
