-- expect: RG001@8:high RG002@9:high
-- `ready and amount or 1` passes the client value on; it is not a yes/no test.
local lastFired = {}

GiveRemote.OnServerEvent:Connect(function(player, ready, amount)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	local n = ready and amount or 1
	player.leaderstats.Coins.Value += amount
end)
