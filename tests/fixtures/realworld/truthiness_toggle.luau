-- expect: none
-- A block toggle: the client value is only tested for truthiness.
local lastFired = {}

BlockRemote.OnServerEvent:Connect(function(player, blocking)
	if lastFired[player] and os.clock() - lastFired[player] < 0.2 then
		return
	end
	lastFired[player] = os.clock()
	local humanoid = player.Character and player.Character:FindFirstChildOfClass("Humanoid")
	if not humanoid then
		return
	end
	if blocking then
		humanoid.WalkSpeed = 2
	else
		humanoid.WalkSpeed = 16
	end
end)
