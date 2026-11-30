local ReplicatedStorage = game:GetService("ReplicatedStorage")
local CollectRemote = ReplicatedStorage.Remotes.CollectCoins
local cooldown = {}

CollectRemote.OnServerEvent:Connect(function(player, amount)
	if type(amount) ~= "number" then
		return
	end
	if cooldown[player] and os.clock() - cooldown[player] < 1 then
		return
	end
	cooldown[player] = os.clock()
	local leaderstats = player:FindFirstChild("leaderstats")
	leaderstats.Coins.Value += amount
end)
