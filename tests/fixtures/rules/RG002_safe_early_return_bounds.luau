local ReplicatedStorage = game:GetService("ReplicatedStorage")
local CollectRemote = ReplicatedStorage.Remotes.CollectCoins
local cooldown = {}
local MAX_PICKUP = 50

CollectRemote.OnServerEvent:Connect(function(player, amount)
	if type(amount) ~= "number" then
		return
	end
	if amount < 1 or amount > MAX_PICKUP then
		return
	end
	if cooldown[player] and os.clock() - cooldown[player] < 1 then
		return
	end
	cooldown[player] = os.clock()
	player.leaderstats.Coins.Value += amount
end)
