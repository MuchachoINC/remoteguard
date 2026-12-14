-- expect: RG003@10:medium
-- A later IsA that only prints does not protect the reward read earlier.
local lastFired = {}

ClaimRemote.OnServerEvent:Connect(function(player, chest)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(chest) ~= "Instance" then return end
	local coins = player.leaderstats.Coins
	local reward = chest:GetAttribute("Reward")
	print(chest:IsA("Model"))
	coins.Value += reward
end)
