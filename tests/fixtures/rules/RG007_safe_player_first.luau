local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Players = game:GetService("Players")
local GiftRemote = ReplicatedStorage.Remotes.SendGift
local lastUsed = {}

GiftRemote.OnServerEvent:Connect(function(player, targetName)
	if typeof(targetName) ~= "string" then
		return
	end
	if lastUsed[player] and os.clock() - lastUsed[player] < 5 then
		return
	end
	lastUsed[player] = os.clock()
	print(player.Name, Players:FindFirstChild(targetName))
end)
