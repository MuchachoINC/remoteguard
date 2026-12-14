-- expect: RG003@10:medium
-- The reward is read before the later Parent check, so the check does not protect it.
local lastFired = {}

ClaimRemote.OnServerEvent:Connect(function(player, chest)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(chest) ~= "Instance" then return end
	local coins = player.leaderstats.Coins
	local reward = chest:GetAttribute("Reward")
	if chest.Parent ~= workspace.Chests then return end
	coins.Value += reward
end)
