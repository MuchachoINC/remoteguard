local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Players = game:GetService("Players")
local GiftRemote = ReplicatedStorage.Remotes.SendGift
local lastUsed = {}

GiftRemote.OnServerEvent:Connect(function(user, player)
	if typeof(player) ~= "string" then
		return
	end
	if lastUsed[user] and os.clock() - lastUsed[user] < 5 then
		return
	end
	lastUsed[user] = os.clock()
	local target = Players:FindFirstChild(player)
	print(user.Name, target)
end)
