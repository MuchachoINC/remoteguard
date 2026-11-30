local ReplicatedStorage = game:GetService("ReplicatedStorage")
local BuyRemote = ReplicatedStorage.Remotes.BuyItem
local lastUsed = {}
local purchaseLog = {}

BuyRemote.OnServerEvent:Connect(function(player, itemName, quantity)
	if typeof(itemName) ~= "string" or typeof(quantity) ~= "number" then
		return
	end
	local now = os.clock()
	if lastUsed[player] and now - lastUsed[player] < 0.5 then
		return
	end
	lastUsed[player] = now
	local total = quantity * 5
	purchaseLog[player.UserId] = total
end)
