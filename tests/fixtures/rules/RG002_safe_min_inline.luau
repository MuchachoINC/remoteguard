local ReplicatedStorage = game:GetService("ReplicatedStorage")
local SprintRemote = ReplicatedStorage.Remotes.Sprint
local lastUsed = {}

SprintRemote.OnServerEvent:Connect(function(player, speed)
	if typeof(speed) ~= "number" then
		return
	end
	if lastUsed[player] and os.clock() - lastUsed[player] < 0.5 then
		return
	end
	lastUsed[player] = os.clock()
	local humanoid = player.Character and player.Character:FindFirstChildOfClass("Humanoid")
	if humanoid then
		humanoid.WalkSpeed = math.min(speed, 24)
	end
end)
