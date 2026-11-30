local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ChatRemote = ReplicatedStorage.Remotes.SendMessage
local history = {}

ChatRemote.OnServerEvent:Connect(function(player, message)
	if typeof(message) ~= "string" or #message > 100 then
		return
	end
	table.insert(history, message)
end)
