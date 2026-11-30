local ReplicatedStorage = game:GetService("ReplicatedStorage")
local CheckRemote = ReplicatedStorage.Remotes.CheckIn
local AskClient = ReplicatedStorage.Remotes.AskClient
local debounce = {}

CheckRemote.OnServerEvent:Connect(function(player)
	if debounce[player] then
		return
	end
	debounce[player] = true
	local ok, answer = pcall(function()
		return AskClient:InvokeClient(player)
	end)
	if ok then
		print(answer)
	end
	debounce[player] = nil
end)
