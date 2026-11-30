local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local BuyRemote = ReplicatedStorage.Remotes.BuyItem
local lastUsed = {}
local purchaseLog = {}

BuyRemote.OnServerEvent:Connect(function(player, itemName, quantity)
	local now = os.clock()
	if lastUsed[player] and now - lastUsed[player] < 0.5 then
		return
	end
	lastUsed[player] = now
	local total = quantity * 5
	purchaseLog[player.UserId] = total
end)
