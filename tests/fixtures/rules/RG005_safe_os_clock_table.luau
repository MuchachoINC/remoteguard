local ReplicatedStorage = game:GetService("ReplicatedStorage")
local EmoteRemote = ReplicatedStorage.Remotes.PlayEmote
local lastEmote = {}

EmoteRemote.OnServerEvent:Connect(function(player, emote)
	if type(emote) ~= "string" then
		return
	end
	local now = os.clock()
	if lastEmote[player] and now - lastEmote[player] < 2 then
		return
	end
	lastEmote[player] = now
	print(player.Name, "plays", emote)
end)
