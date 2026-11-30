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
	local character = player.Character
	local humanoid = character and character:FindFirstChildOfClass("Humanoid")
	if humanoid then
		humanoid.WalkSpeed = speed
	end
end)
