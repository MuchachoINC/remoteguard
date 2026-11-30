local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ChatRemote = ReplicatedStorage.Remotes.SendMessage
local debounce = {}

ChatRemote.OnServerEvent:Connect(function(player, message)
	if typeof(message) ~= "string" then
		return
	end
	if debounce[player] then
		return
	end
	debounce[player] = true
	print(message)
	task.wait(1)
	debounce[player] = nil
end)
