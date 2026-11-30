local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Players = game:GetService("Players")
local TradeRemote = ReplicatedStorage.Remotes.RequestTrade
local cooldown = {}

TradeRemote.OnServerEvent:Connect(function(plr, targetPlayerName)
	if typeof(targetPlayerName) ~= "string" then
		return
	end
	if cooldown[plr] and os.clock() - cooldown[plr] < 5 then
		return
	end
	cooldown[plr] = os.clock()
	print(plr.Name, Players:FindFirstChild(targetPlayerName))
end)
