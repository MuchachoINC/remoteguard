local ReplicatedStorage = game:GetService("ReplicatedStorage")
local SetTitle = ReplicatedStorage.Remotes.SetTitle
local lastUsed = {}

SetTitle.OnServerEvent:Connect(function(player, title)
	if typeof(title) ~= "string" or #title > 20 then
		return
	end
	if lastUsed[player] and os.clock() - lastUsed[player] < 3 then
		return
	end
	lastUsed[player] = os.clock()
	player.leaderstats.Title.Value = title
end)
