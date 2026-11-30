local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ReadyRemote = ReplicatedStorage.Remotes.PlayerReady
local ready = {}

ReadyRemote.OnServerEvent:Connect(function(player)
	ready[player] = true
end)
