local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ClaimRemote = ReplicatedStorage.Remotes.ClaimReward
local lastClaim = {}

ClaimRemote.OnServerEvent:Connect(function(player, amount)
	if typeof(amount) ~= "number" then
		return
	end
	if lastClaim[player] and os.time() - lastClaim[player] < 60 then
		return
	end
	lastClaim[player] = os.time()
	amount = math.clamp(amount, 1, 10)
	player.leaderstats.Gold.Value += amount
end)
