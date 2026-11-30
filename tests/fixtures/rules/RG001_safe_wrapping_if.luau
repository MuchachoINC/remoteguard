local ReplicatedStorage = game:GetService("ReplicatedStorage")
local SetTitle = ReplicatedStorage.Remotes.SetTitle
local lastUsed = {}
local titles = {}

SetTitle.OnServerEvent:Connect(function(player, title)
	local now = os.clock()
	if lastUsed[player] and now - lastUsed[player] < 3 then
		return
	end
	lastUsed[player] = now
	if type(title) == "string" then
		titles[player.UserId] = title:sub(1, 20)
	end
end)
