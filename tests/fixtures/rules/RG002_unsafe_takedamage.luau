local ReplicatedStorage = game:GetService("ReplicatedStorage")
local HitRemote = ReplicatedStorage.Remotes.DealDamage
local lastUsed = {}

HitRemote.OnServerEvent:Connect(function(player, targetHumanoid, damage)
	if typeof(damage) ~= "number" then
		return
	end
	local now = os.clock()
	if lastUsed[player] and now - lastUsed[player] < 0.4 then
		return
	end
	lastUsed[player] = now
	local humanoid = player.Character and player.Character:FindFirstChildOfClass("Humanoid")
	if humanoid then
		humanoid:TakeDamage(damage)
	end
end)
