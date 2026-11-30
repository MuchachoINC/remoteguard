local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Players = game:GetService("Players")
local TradeRemote = ReplicatedStorage.Remotes.RequestTrade
local cooldown = {}

TradeRemote.OnServerEvent:Connect(function(src, targetPlr)
	if typeof(targetPlr) ~= "string" then
		return
	end
	if cooldown[src] and os.clock() - cooldown[src] < 5 then
		return
	end
	cooldown[src] = os.clock()
	print(src.Name, Players:FindFirstChild(targetPlr))
end)
