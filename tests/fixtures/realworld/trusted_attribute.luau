-- expect: RG003@10:medium
-- The server trusts a value stored on whatever object the client sends.
local lastFired = {}

ClaimRemote.OnServerEvent:Connect(function(player, chest)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(chest) ~= "Instance" then return end
	local coins = player.leaderstats.Coins
	local reward = chest:GetAttribute("Reward")
	coins.Value += reward
end)
