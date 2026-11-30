local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ClaimRemote = ReplicatedStorage.Remotes.ClaimReward
local lastClaim = {}
local MULTIPLIER = 2

ClaimRemote.OnServerEvent:Connect(function(player, amount)
	if typeof(amount) ~= "number" then
		return
	end
	if lastClaim[player] and os.time() - lastClaim[player] < 60 then
		return
	end
	lastClaim[player] = os.time()
	local reward = amount * MULTIPLIER
	local gold = player.leaderstats.Gold
	gold.Value += reward
end)
